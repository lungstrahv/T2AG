"""Offline dual-pane Fold Atlas simulation lab exporter, derived from committed facts.

Enforces three hard gates before emitting self-contained single-file HTML:
1. PREDICTION_REQUIRED: an attributed student blind prediction must exist in the
   target course before any lab HTML can be produced.
2. INVARIANT_CHECK_FAILED: at least one valid branch is required and every point
   on every valid=True branch must satisfy finite |residual| <= tolerance.
3. EXTERNAL_ASSET_FORBIDDEN & LAB_EXPORT_CONFLICT: zero external URLs or raw
   HTML tags, full escaping, and SHA-256 manifest protection against overwriting
   manual edits when overwrite=False.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import tempfile

from t2ag_next.core.digests import digest
from t2ag_next.core.journal import Journal
from t2ag_next.core.localization import resolve_language
from t2ag_next.core.model import DomainError, get, parse_json, require
from t2ag_next.domains.course import episode_evidence
from t2ag_next.projections.lesson_log import _component, _safe_target


_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_RESERVED_NAMES = re.compile(r"(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])$")
_EXTERNAL_URL_RE = re.compile(
    r"(?i)(?:https?|ftp|wss?)://|(?<![A-Za-z0-9_])//(?=[A-Za-z0-9_.-])|\b(?:javascript|vbscript|data\s*:\s*text/html)\s*:"
)
_RAW_HTML_RE = re.compile(
    r"(?i)<\s*/\s*[A-Za-z][A-Za-z0-9:-]*\s*>|<[A-Za-z][A-Za-z0-9:-]*(?:\s*/\s*>|\s*>|\s+[^<>]*>)|<\s*(?:script|iframe|style|link|img|svg|object|embed|meta|base|form)\b|<!--"
)
_POST_RENDER_EXTERNAL_RE = re.compile(r"(?i)(?:https?|ftp|wss?)://|(?<![A-Za-z0-9_])//(?=[A-Za-z0-9_.-])")

_UI_TEXT = {
    "zh": {
        "badge": "离线科学仿真图谱 · Fold Atlas",
        "course_activity": "课程 / 活动",
        "prompt_label": "探究问题",
        "phase_title": "参数与前提相图",
        "phase_hint": "点击或拖动曲线查看各采样点状态；点击分叉点切换分支",
        "legend_valid": "实线：假设与守恒成立",
        "legend_invalid": "虚线：临界越界 / 模型失效",
        "legend_bifurcation": "分叉点（可点击切换）",
        "legend_prediction": "★ 学生盲猜落点",
        "branches_label": "分支路径",
        "point_slider": "采样点",
        "prev_point": "上一点",
        "next_point": "下一点",
        "state_title": "状态投影与守恒对账",
        "state_projection": "实时物理 / 数学状态",
        "numeric_only": "当前采样点仅含数值读数",
        "assumption_title": "当前分支前提与假设",
        "residual_title": "守恒 / 不变量残差检验",
        "status_valid": "前提成立 · 守恒校验通过",
        "status_invalid": "禁区警示 · 前提失效或守恒破坏",
        "residual_readout": "|残差| = {res} · 容差上限 = {tol}",
        "tol_tick": "容差阈值",
        "compare_title": "你的盲猜原话 vs 实际仿真结论",
        "prediction_heading": "你的盲猜原话",
        "prediction_ref_label": "凭证来源",
        "prediction_marker_label": "相图落点",
        "conclusion_heading": "实际仿真结论",
        "valid_badge": "成立",
        "invalid_badge": "失效禁区",
        "default_x_axis": "参数 x",
        "default_y_axis": "参数 y",
        "auto_conclusion_both": "成立路径（{valid}）；越界或模型失效路径（{invalid}）。",
        "auto_conclusion_valid": "成立路径（{valid}），所有采样点残差均在容差上限内。",
    },
    "en": {
        "badge": "Offline Science Lab Atlas · Fold Atlas",
        "course_activity": "Course / Activity",
        "prompt_label": "Investigation Prompt",
        "phase_title": "Parameter & Assumption Phase Diagram",
        "phase_hint": "Click or drag along any curve to inspect points; click bifurcations to switch branches",
        "legend_valid": "Solid: Assumptions & invariant hold",
        "legend_invalid": "Dashed: Breakdown / critical violation",
        "legend_bifurcation": "Bifurcation (click to switch)",
        "legend_prediction": "★ Student blind prediction",
        "branches_label": "Branches",
        "point_slider": "Sample point",
        "prev_point": "Prev",
        "next_point": "Next",
        "state_title": "State Projection & Invariant Check",
        "state_projection": "Live Physical / Mathematical State",
        "numeric_only": "Numeric readouts only at this sample point",
        "assumption_title": "Active Branch Assumption",
        "residual_title": "Conservation / Invariant Residual Check",
        "status_valid": "Valid regime · Invariant verified",
        "status_invalid": "Warning zone · Breakdown or residual exceeded",
        "residual_readout": "|residual| = {res} · tolerance = {tol}",
        "tol_tick": "Tolerance",
        "compare_title": "Your Blind Prediction vs. Simulation Finding",
        "prediction_heading": "Your Blind Prediction",
        "prediction_ref_label": "Evidence ref",
        "prediction_marker_label": "Phase marker",
        "conclusion_heading": "Simulation Finding",
        "valid_badge": "Valid",
        "invalid_badge": "Breakdown",
        "default_x_axis": "Parameter x",
        "default_y_axis": "Parameter y",
        "auto_conclusion_both": "Valid regime(s): {valid}; breakdown / invalid regime(s): {invalid}.",
        "auto_conclusion_valid": "Valid regime(s): {valid}; all sample residuals remain within tolerance.",
    },
}


def _sha(value: str | bytes) -> str:
    return hashlib.sha256(value.encode("utf-8") if isinstance(value, str) else value).hexdigest()


def _nonempty_str(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _finite_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _script_json(value) -> str:
    return (
        json.dumps(value, ensure_ascii=False, allow_nan=False)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _check_safe_string(text: str, path: str) -> None:
    if _EXTERNAL_URL_RE.search(text) or _RAW_HTML_RE.search(text):
        raise DomainError(
            "EXTERNAL_ASSET_FORBIDDEN",
            f"External URLs and raw HTML tags are forbidden in lab exports ({path}).",
            {"path": path},
        )


def _scan_strings(value, path: str = "spec") -> None:
    if isinstance(value, str):
        _check_safe_string(value, path)
    elif isinstance(value, dict):
        for k, v in value.items():
            require(isinstance(k, str), "LAB_SPEC_INVALID", f"Object keys must be strings ({path}).")
            _check_safe_string(k, f"{path}.<key>")
            _scan_strings(v, f"{path}.{k}")
    elif isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            _scan_strings(item, f"{path}[{idx}]")


def _scan_finite_numbers(value, path: str) -> None:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            raise DomainError("INVARIANT_CHECK_FAILED", f"Non-finite number in {path}.", {"path": path})
        return
    if isinstance(value, dict):
        for k, v in value.items():
            _scan_finite_numbers(v, f"{path}.{k}")
        return
    if isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            _scan_finite_numbers(item, f"{path}[{idx}]")
        return
    raise DomainError("LAB_SPEC_INVALID", f"Unsupported value type in {path}.", {"path": path})


def _param_pair(value, label: str) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise DomainError("INVARIANT_CHECK_FAILED", f"{label} must be a [x, y] pair of finite floats.")
    x, y = value[0], value[1]
    if not (_finite_number(x) and _finite_number(y)):
        raise DomainError("INVARIANT_CHECK_FAILED", f"{label} coordinates must be finite numbers.")
    return [float(x), float(y)]


def _check_ref_metadata(ref: dict, entity: dict, item: dict, state: dict) -> None:
    if "sha256" in ref:
        if ref["sha256"] not in (digest(item), item.get("sha256"), item.get("blob_sha256")):
            raise DomainError("PREDICTION_REQUIRED", "Prediction reference digest does not match retained content.")
    if "event_seq" in ref:
        seq = ref["event_seq"]
        if type(seq) is not int or seq < 0 or seq > state.get("revision", -1):
            raise DomainError("PREDICTION_REQUIRED", "Prediction reference sequence is unverifiable.")
        if entity.get("history_only") or entity.get("migration_requires_reconciliation"):
            raise DomainError("PREDICTION_REQUIRED", "Prediction reference is from an unreconciled historical source.")


def _resolve_prediction(state: dict, course_id: str, spec: dict) -> str:
    ref = spec.get("prediction_ref")
    if not isinstance(ref, dict) or not _nonempty_str(ref.get("kind")) or not _nonempty_str(ref.get("id")):
        raise DomainError(
            "PREDICTION_REQUIRED",
            "An attributed student prediction_ref is required before exporting a lab atlas.",
        )
    if spec.get("student_prediction_marker") is None:
        raise DomainError(
            "PREDICTION_REQUIRED",
            "A student_prediction_marker is required before exporting a lab atlas.",
        )

    kind = ref["kind"]
    identity = ref["id"]
    if kind in {"attempt", "block", "study_note"}:
        resolved = episode_evidence.resolve_ref(state, ref, usage="student_words", course_id=course_id)
        if resolved.get("status") != "resolved":
            raise DomainError(
                "PREDICTION_REQUIRED",
                f"Prediction reference could not be resolved as student words in course '{course_id}': {resolved.get('reason', 'invalid')}.",
                {"prediction_ref": deepcopy(ref), "reason": resolved.get("reason")},
            )
        evidence = resolved["evidence"]
        text = str(evidence.get("answer") or evidence.get("text") or evidence.get("body") or "").strip()
        if not text:
            raise DomainError("PREDICTION_REQUIRED", "Resolved student prediction is empty.")
        _check_safe_string(text, "prediction_text")
        return text

    if kind == "question":
        if not set(ref) <= {"kind", "id", "event_seq", "sha256"}:
            raise DomainError("PREDICTION_REQUIRED", "Invalid question prediction_ref shape.")
        question = get(state, "question", identity, False)
        if not isinstance(question, dict):
            raise DomainError("PREDICTION_REQUIRED", f"Missing prediction question: {identity}.")
        owner = question.get("course_id")
        if not owner and _nonempty_str(question.get("activity_id")):
            activity = get(state, "activity", question["activity_id"], False)
            owner = activity.get("course_id") if isinstance(activity, dict) else None
        if owner != course_id:
            raise DomainError("PREDICTION_REQUIRED", "Prediction question belongs to another or unknown course.")
        _check_ref_metadata(ref, question, question, state)
        actor = question.get("student") or {}
        raw_text = question.get("text")
        if actor.get("role") != "student" or not _nonempty_str(raw_text):
            raise DomainError("PREDICTION_REQUIRED", "Prediction question lacks non-empty attributed student text.")
        text = raw_text.strip()
        _check_safe_string(text, "prediction_text")
        return text

    if kind == "dialogue":
        if not set(ref) <= {"kind", "id", "member", "entry_id", "event_seq", "sha256"}:
            raise DomainError("PREDICTION_REQUIRED", "Invalid dialogue prediction_ref shape.")
        dialogue = get(state, "dialogue", identity, False)
        if not isinstance(dialogue, dict):
            raise DomainError("PREDICTION_REQUIRED", f"Missing prediction dialogue: {identity}.")
        owner = dialogue.get("course_id")
        if not owner:
            anchor = dialogue.get("anchor")
            if isinstance(anchor, dict) and _nonempty_str(anchor.get("anchor_kind")) and _nonempty_str(anchor.get("anchor_id")):
                ak, aid = anchor["anchor_kind"], anchor["anchor_id"]
                if ak == "course":
                    owner = aid
                else:
                    target_obj = get(state, ak, aid, False)
                    if isinstance(target_obj, dict):
                        owner = episode_evidence._course(state, ak, target_obj)
        if owner != course_id:
            raise DomainError("PREDICTION_REQUIRED", "Prediction dialogue does not belong to the target course.")
        entries = dialogue.get("entries") or []
        entry = None
        if ref.get("member") is not None:
            member = ref["member"]
            if not isinstance(member, dict) or set(member) != {"entry_id"} or not _nonempty_str(member.get("entry_id")):
                raise DomainError("PREDICTION_REQUIRED", "Dialogue member must identify entry_id.")
            entry = next((row for row in entries if isinstance(row, dict) and row.get("entry_id") == member["entry_id"]), None)
        elif "entry_id" in ref:
            if not _nonempty_str(ref.get("entry_id")):
                raise DomainError("PREDICTION_REQUIRED", "Dialogue entry_id must be non-empty.")
            entry = next((row for row in entries if isinstance(row, dict) and row.get("entry_id") == ref["entry_id"]), None)
        else:
            candidates = [
                row
                for row in entries
                if isinstance(row, dict)
                and (row.get("actor") or {}).get("role") == "student"
                and _nonempty_str(row.get("body") or row.get("text"))
            ]
            entry = candidates[-1] if candidates else None
        if not isinstance(entry, dict):
            raise DomainError("PREDICTION_REQUIRED", "Referenced student dialogue entry is missing.")
        _check_ref_metadata(ref, dialogue, entry, state)
        actor = entry.get("actor") or {}
        raw_text = entry.get("body") or entry.get("text")
        if actor.get("role") != "student" or not _nonempty_str(raw_text):
            raise DomainError("PREDICTION_REQUIRED", "Dialogue entry must carry non-empty student words.")
        text = raw_text.strip()
        _check_safe_string(text, "prediction_text")
        return text

    raise DomainError("PREDICTION_REQUIRED", f"Unsupported prediction_ref kind '{kind}'.")


def _validate_spec_and_invariants(spec: dict) -> tuple[float, dict, list[dict], list[dict]]:
    raw_tol = spec.get("tolerance", 1e-3)
    if not _finite_number(raw_tol) or float(raw_tol) <= 0:
        raise DomainError("INVARIANT_CHECK_FAILED", "Tolerance must be a positive finite number.")
    tolerance = float(raw_tol)

    raw_marker = spec.get("student_prediction_marker")
    if not isinstance(raw_marker, dict) or not _nonempty_str(raw_marker.get("label")):
        raise DomainError("INVARIANT_CHECK_FAILED", "student_prediction_marker must include label and [x, y] param.")
    marker = {
        "param": _param_pair(raw_marker.get("param"), "student_prediction_marker.param"),
        "label": raw_marker["label"].strip(),
    }

    raw_branches = spec.get("branches")
    if not isinstance(raw_branches, list) or not raw_branches:
        raise DomainError("INVARIANT_CHECK_FAILED", "spec['branches'] must be a non-empty list.")

    seen_ids: set[str] = set()
    branches: list[dict] = []
    for b_idx, branch in enumerate(raw_branches):
        if not isinstance(branch, dict):
            raise DomainError("INVARIANT_CHECK_FAILED", f"Branch #{b_idx} must be an object.")
        bid = branch.get("id")
        label = branch.get("label")
        valid = branch.get("valid")
        note = branch.get("assumption_note")
        points = branch.get("points")
        if not _nonempty_str(bid) or bid in seen_ids:
            raise DomainError("INVARIANT_CHECK_FAILED", f"Branch #{b_idx} needs a unique non-empty id.")
        if not _nonempty_str(label) or type(valid) is not bool or not _nonempty_str(note):
            raise DomainError(
                "INVARIANT_CHECK_FAILED",
                f"Branch '{bid}' requires non-empty label, boolean valid flag, and assumption_note.",
            )
        if not isinstance(points, list) or not points:
            raise DomainError("INVARIANT_CHECK_FAILED", f"Branch '{bid}' must contain at least one point.")
        seen_ids.add(bid)

        norm_points: list[dict] = []
        for p_idx, point in enumerate(points):
            if not isinstance(point, dict):
                raise DomainError("INVARIANT_CHECK_FAILED", f"Branch '{bid}' point #{p_idx} must be an object.")
            param = _param_pair(point.get("param"), f"branches[{bid}].points[{p_idx}].param")
            p_state = point.get("state")
            if not isinstance(p_state, dict):
                raise DomainError("INVARIANT_CHECK_FAILED", f"Branch '{bid}' point #{p_idx} requires a state dict.")
            _scan_finite_numbers(p_state, f"branches[{bid}].points[{p_idx}].state")
            raw_res = point.get("invariant_residual")
            if not _finite_number(raw_res):
                raise DomainError(
                    "INVARIANT_CHECK_FAILED",
                    f"Branch '{bid}' point #{p_idx} requires a finite invariant_residual.",
                    {"branch_id": bid, "point_index": p_idx},
                )
            residual = float(raw_res)
            if valid and abs(residual) > tolerance:
                raise DomainError(
                    "INVARIANT_CHECK_FAILED",
                    f"Valid branch '{bid}' point #{p_idx} violates tolerance ({abs(residual)} > {tolerance}).",
                    {"branch_id": bid, "point_index": p_idx, "invariant_residual": residual, "tolerance": tolerance},
                )
            norm_points.append({"param": param, "state": deepcopy(p_state), "invariant_residual": residual})

        branches.append({
            "id": bid,
            "label": label.strip(),
            "valid": valid,
            "assumption_note": note.strip(),
            "points": norm_points,
        })

    if not any(branch["valid"] for branch in branches):
        raise DomainError("INVARIANT_CHECK_FAILED", "At least one branch with valid=True is required.")

    bifurcations: list[dict] = []
    raw_bifs = spec.get("bifurcations")
    if raw_bifs is not None:
        if not isinstance(raw_bifs, list):
            raise DomainError("INVARIANT_CHECK_FAILED", "spec['bifurcations'] must be a list when provided.")
        for idx, item in enumerate(raw_bifs):
            if not isinstance(item, dict) or not _nonempty_str(item.get("label")):
                raise DomainError("INVARIANT_CHECK_FAILED", f"Bifurcation #{idx} must include label and param.")
            norm_item = {
                "param": _param_pair(item.get("param"), f"bifurcations[{idx}].param"),
                "label": item["label"].strip(),
            }
            if "branch_ids" in item and item["branch_ids"] is not None:
                bids = item["branch_ids"]
                if not isinstance(bids, list) or not all(isinstance(x, str) and x in seen_ids for x in bids):
                    raise DomainError("INVARIANT_CHECK_FAILED", f"Bifurcation #{idx} references unknown branch_ids.")
                norm_item["branch_ids"] = list(bids)
            if _nonempty_str(item.get("note")):
                norm_item["note"] = item["note"].strip()
            bifurcations.append(norm_item)

    return tolerance, marker, branches, bifurcations


def _param_axes(spec: dict, ui: dict) -> dict:
    raw = spec.get("param_axes")
    x_label, y_label = ui["default_x_axis"], ui["default_y_axis"]
    if isinstance(raw, dict):
        if _nonempty_str(raw.get("x_label")):
            x_label = raw["x_label"].strip()
        if _nonempty_str(raw.get("y_label")):
            y_label = raw["y_label"].strip()
    elif isinstance(raw, (list, tuple)) and len(raw) >= 2:
        if isinstance(raw[0], dict) and _nonempty_str(raw[0].get("label")):
            x_label = raw[0]["label"].strip()
        elif _nonempty_str(raw[0]):
            x_label = raw[0].strip()
        if isinstance(raw[1], dict) and _nonempty_str(raw[1].get("label")):
            y_label = raw[1]["label"].strip()
        elif _nonempty_str(raw[1]):
            y_label = raw[1].strip()
    return {"x_label": x_label, "y_label": y_label}


def _simulation_conclusion(spec: dict, branches: list[dict], ui: dict) -> str:
    for key_name in ("conclusion", "simulation_conclusion", "summary"):
        if _nonempty_str(spec.get(key_name)):
            return spec[key_name].strip()
    valid_labels = ", ".join(b["label"] for b in branches if b["valid"])
    invalid_labels = ", ".join(b["label"] for b in branches if not b["valid"])
    if invalid_labels:
        return ui["auto_conclusion_both"].format(valid=valid_labels, invalid=invalid_labels)
    return ui["auto_conclusion_valid"].format(valid=valid_labels)


def _lab_paths(store: Journal, course_id: str, activity_id: str, slug: str) -> tuple[Path, Path, Path]:
    safe_course = _component(course_id, course=True)
    namespaced = activity_id.startswith(course_id + "/")
    local = activity_id[len(course_id) + 1:] if namespaced else activity_id
    require(bool(local), "LAB_SPEC_INVALID", "Activity ID needs a distinct local identity.")
    safe_activity = _component(local, force=not namespaced, identity="activity:" + activity_id)
    require(
        isinstance(slug, str) and bool(_SLUG_RE.fullmatch(slug)) and not _RESERVED_NAMES.fullmatch(slug),
        "LAB_SPEC_INVALID",
        "Lab slug must be a safe path identifier (alphanumeric, hyphen, underscore).",
    )
    labs_dir = store.root / "exports" / safe_course / safe_activity / "labs"
    return labs_dir, labs_dir / f"{slug}.html", labs_dir / ".lab-manifest.json"


def _atomic_write_bytes(store: Journal, target: Path, content: bytes, expected_old: bytes | None) -> bool:
    _safe_target(target)
    if expected_old == content:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    _safe_target(target)
    fd, temporary = tempfile.mkstemp(prefix=".lab-atlas-", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        current = target.read_bytes() if target.exists() else None
        require(
            current == expected_old,
            "LAB_EXPORT_CONFLICT",
            "The target lab file changed concurrently during export; existing edits were preserved.",
        )
        _safe_target(target)
        os.replace(temporary, target)
        store._directory_sync(target.parent)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return True


def _render_html(payload: dict, ui: dict, language: str) -> bytes:
    title_esc = html.escape(payload["title"], quote=True)
    badge_esc = html.escape(ui["badge"], quote=True)
    course_act_esc = html.escape(f"{payload['course_id']} · {payload['activity_id']}", quote=True)
    prompt_esc = html.escape(payload["question_prompt"], quote=True)
    data_json = _script_json(payload)
    ui_json = _script_json(ui)

    document = f'''<!doctype html>
<html lang="{language}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title_esc} — {badge_esc}</title>
<style>
:root{{--bg:#f6f8fb;--card:#ffffff;--ink:#0f172a;--muted:#475569;--line:#dde3ec;--grid:#e7ecf3;--valid:#0f766e;--valid-soft:#ecfdf5;--valid-border:#86efac;--invalid:#dc2626;--invalid-soft:#fef2f2;--invalid-border:#fca5a5;--gold:#d97706;--gold-soft:#fffbeb;--accent:#0369a1}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}}
.wrap{{max-width:1280px;margin:0 auto;padding:20px 22px 34px}}
.hero{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 22px;box-shadow:0 2px 10px rgba(15,23,42,.04);margin-bottom:18px}}
.hero-top{{display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between;margin-bottom:8px}}
.pill{{display:inline-flex;align-items:center;gap:6px;padding:3px 10px;border-radius:999px;font-size:12px;font-weight:600;background:#eef2f7;color:#334155;border:1px solid var(--line)}}
.pill-accent{{background:#e0f2fe;color:#075985;border-color:#bae6fd}}
h1{{margin:4px 0 8px;font-size:22px;line-height:1.3;letter-spacing:-0.01em}}
.prompt-box{{background:#f8fafc;border-left:3px solid var(--accent);padding:10px 14px;border-radius:0 8px 8px 0;color:#1e293b;font-size:14px}}
.prompt-label{{font-size:11px;text-transform:uppercase;letter-spacing:0.06em;color:var(--muted);font-weight:700;margin-bottom:2px}}
.atlas-grid{{display:grid;grid-template-columns:minmax(340px,1.08fr) minmax(340px,1fr);gap:18px;align-items:start}}
@media(max-width:920px){{.atlas-grid{{grid-template-columns:1fr}}}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 18px;box-shadow:0 2px 10px rgba(15,23,42,.04)}}
.card-head{{display:flex;justify-content:space-between;align-items:baseline;gap:10px;flex-wrap:wrap;margin-bottom:6px}}
.card-title{{margin:0;font-size:16px;font-weight:700}}
.muted{{color:var(--muted);font-size:12.5px;margin:0}}
.legend{{display:flex;flex-wrap:wrap;gap:10px 16px;margin:10px 0 12px;font-size:12px;color:var(--muted)}}
.leg-item{{display:inline-flex;align-items:center;gap:6px}}
.sw-solid{{width:22px;height:3px;background:var(--valid);border-radius:2px}}
.sw-dashed{{width:22px;height:0;border-top:3px dashed var(--invalid)}}
.sw-diamond{{width:10px;height:10px;background:#f59e0b;border:1.5px solid #78350f;transform:rotate(45deg);display:inline-block}}
.svg-frame{{background:#fbfcfe;border:1px solid var(--line);border-radius:10px;overflow:hidden;user-select:none;touch-action:none}}
svg{{display:block;width:100%;height:auto}}
.controls{{margin-top:12px;display:flex;flex-direction:column;gap:10px}}
.branch-tabs{{display:flex;flex-wrap:wrap;gap:7px;align-items:center}}
.branch-btn{{appearance:none;border:1px solid var(--line);background:#f8fafc;color:var(--ink);border-radius:9px;padding:5px 11px;font-size:12.5px;font-weight:600;cursor:pointer;display:inline-flex;align-items:center;gap:6px;transition:all .15s ease}}
.branch-btn:hover{{border-color:#94a3b8}}
.branch-btn.active{{background:#0f172a;color:#ffffff;border-color:#0f172a}}
.branch-tag{{font-size:10.5px;padding:1px 6px;border-radius:999px;font-weight:700}}
.tag-valid{{background:#dcfce7;color:#166534}}
.tag-invalid{{background:#fee2e2;color:#991b1b}}
.slider-row{{display:flex;align-items:center;gap:10px;font-size:12.5px;color:var(--muted)}}
.slider-row input[type=range]{{flex:1;accent-color:var(--accent)}}
.step-btn{{appearance:none;border:1px solid var(--line);background:#ffffff;color:var(--ink);border-radius:7px;padding:3px 9px;font-size:12px;cursor:pointer}}
.step-btn:hover{{background:#f1f5f9}}
.right-stack{{display:flex;flex-direction:column;gap:14px}}
.subcard{{border:1px solid var(--line);border-radius:10px;padding:12px 14px;background:#fbfcfe}}
.subcard-head{{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px}}
.subcard-title{{margin:0;font-size:13.5px;font-weight:700;color:#1e293b}}
.status-pill{{font-size:12px;font-weight:700;padding:3px 10px;border-radius:999px;border:1px solid transparent}}
.status-ok{{background:var(--valid-soft);color:#166534;border-color:var(--valid-border)}}
.status-bad{{background:var(--invalid-soft);color:#991b1b;border-color:var(--invalid-border)}}
.readouts{{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px;margin-top:10px}}
.ro-tile{{background:#ffffff;border:1px solid var(--line);border-radius:8px;padding:6px 9px}}
.ro-key{{font-size:11px;color:var(--muted);display:block}}
.ro-val{{font:600 13px/1.35 ui-monospace,SFMono-Regular,Consolas,monospace;color:var(--ink)}}
.assumption-text{{margin:4px 0 0;font-size:13.5px;color:#1e293b}}
.meter-wrap{{position:relative;height:14px;background:#e2e8f0;border-radius:999px;overflow:visible;margin:10px 0 6px}}
.meter-fill{{height:100%;border-radius:999px;transition:width .16s ease,background-color .16s ease}}
.meter-tol{{position:absolute;left:50%;top:-4px;bottom:-4px;width:2px;background:#0f172a}}
.meter-tol-lbl{{position:absolute;left:50%;top:-19px;transform:translateX(-50%);font-size:10.5px;font-weight:700;color:#334155;white-space:nowrap}}
.mono{{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:12.5px;color:#334155}}
.compare-grid{{display:grid;grid-template-columns:1fr 1fr;gap:10px}}
@media(max-width:600px){{.compare-grid{{grid-template-columns:1fr}}}}
.compare-box{{background:#ffffff;border:1px solid var(--line);border-radius:9px;padding:10px 12px}}
.compare-pred{{background:var(--gold-soft);border-color:#fde68a}}
.compare-box h4{{margin:0 0 5px;font-size:12.5px;font-weight:700;color:#1e293b}}
.quote{{margin:0 0 8px;font-size:13.5px;color:#0f172a;white-space:pre-wrap}}
.meta-line{{font-size:11.5px;color:var(--muted)}}
</style>
</head>
<body>
<div class="wrap">
  <header class="hero">
    <div class="hero-top">
      <span class="pill pill-accent">{badge_esc}</span>
      <span class="pill">{course_act_esc}</span>
    </div>
    <h1>{title_esc}</h1>
    <div class="prompt-box">
      <div class="prompt-label" id="prompt-lbl"></div>
      <div>{prompt_esc}</div>
    </div>
  </header>

  <main class="atlas-grid">
    <section class="card">
      <div class="card-head">
        <h2 class="card-title" id="phase-title"></h2>
      </div>
      <p class="muted" id="phase-hint"></p>
      <div class="legend" id="phase-legend"></div>
      <div class="svg-frame">
        <svg id="phase-svg" viewBox="0 0 600 380" role="img"></svg>
      </div>
      <div class="controls">
        <div class="branch-tabs" id="branch-tabs"></div>
        <div class="slider-row">
          <span id="slider-lbl"></span>
          <button type="button" class="step-btn" id="btn-prev"></button>
          <input type="range" id="point-slider" min="0" max="0" value="0">
          <button type="button" class="step-btn" id="btn-next"></button>
          <span class="mono" id="point-coord"></span>
        </div>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <h2 class="card-title" id="state-title"></h2>
        <span class="status-pill" id="status-badge"></span>
      </div>
      <div class="right-stack">
        <div class="subcard">
          <div class="subcard-head">
            <h3 class="subcard-title" id="state-proj-title"></h3>
          </div>
          <div class="svg-frame">
            <svg id="state-svg" viewBox="0 0 540 280" role="img"></svg>
          </div>
          <div class="readouts" id="readouts-grid"></div>
        </div>

        <div class="subcard">
          <div class="subcard-head">
            <h3 class="subcard-title" id="assumption-title"></h3>
          </div>
          <p class="assumption-text" id="assumption-note"></p>
        </div>

        <div class="subcard">
          <div class="subcard-head">
            <h3 class="subcard-title" id="residual-title"></h3>
          </div>
          <div class="meter-wrap">
            <div class="meter-fill" id="meter-fill"></div>
            <div class="meter-tol"></div>
            <div class="meter-tol-lbl" id="meter-tol-lbl"></div>
          </div>
          <div class="mono" id="residual-readout"></div>
        </div>

        <div class="subcard">
          <div class="subcard-head">
            <h3 class="subcard-title" id="compare-title"></h3>
          </div>
          <div class="compare-grid">
            <div class="compare-box compare-pred">
              <h4 id="pred-heading"></h4>
              <p class="quote" id="pred-quote"></p>
              <div class="meta-line" id="pred-meta"></div>
            </div>
            <div class="compare-box">
              <h4 id="conc-heading"></h4>
              <p class="quote" id="conc-text"></p>
            </div>
          </div>
        </div>
      </div>
    </section>
  </main>
</div>

<script id="lab-atlas-data" type="application/json">{data_json}</script>
<script id="lab-atlas-ui" type="application/json">{ui_json}</script>
<script>
(function(){{
  const data = JSON.parse(document.getElementById("lab-atlas-data").textContent);
  const ui = JSON.parse(document.getElementById("lab-atlas-ui").textContent);
  const phaseSvg = document.getElementById("phase-svg");
  const stateSvg = document.getElementById("state-svg");
  const SVG_NS = phaseSvg.namespaceURI || ["http:", "", "www.w3.org", "2000", "svg"].join("/");
  const VALID_COLORS = ["#0f766e", "#0369a1", "#4338ca", "#15803d"];
  const INVALID_COLORS = ["#dc2626", "#e11d48", "#b91c1c"];

  const el = id => document.getElementById(id);
  const svgEl = (tag, attrs, parent) => {{
    const node = document.createElementNS(SVG_NS, tag);
    if (attrs) {{
      for (const [k, v] of Object.entries(attrs)) {{
        node.setAttribute(k, String(v));
      }}
    }}
    if (parent) parent.appendChild(node);
    return node;
  }};
  const fmt = num => {{
    if (typeof num !== "number" || !Number.isFinite(num)) return String(num);
    const abs = Math.abs(num);
    if (abs !== 0 && (abs < 1e-3 || abs >= 1e5)) return num.toExponential(3);
    return Number(num.toPrecision(5)).toString();
  }};

  el("prompt-lbl").textContent = ui.prompt_label;
  el("phase-title").textContent = ui.phase_title;
  el("phase-hint").textContent = ui.phase_hint;
  el("slider-lbl").textContent = ui.point_slider;
  el("btn-prev").textContent = ui.prev_point;
  el("btn-next").textContent = ui.next_point;
  el("state-title").textContent = ui.state_title;
  el("state-proj-title").textContent = ui.state_projection;
  el("assumption-title").textContent = ui.assumption_title;
  el("residual-title").textContent = ui.residual_title;
  el("meter-tol-lbl").textContent = ui.tol_tick;
  el("compare-title").textContent = ui.compare_title;
  el("pred-heading").textContent = ui.prediction_heading;
  el("conc-heading").textContent = ui.conclusion_heading;
  el("pred-quote").textContent = data.prediction_text;
  const refDesc = data.prediction_ref.kind + "/" + data.prediction_ref.id;
  const mp = data.student_prediction_marker.param;
  el("pred-meta").textContent = ui.prediction_marker_label + ": ★ (" + fmt(mp[0]) + ", " + fmt(mp[1]) + ") " + data.student_prediction_marker.label + " · " + ui.prediction_ref_label + ": " + refDesc;
  el("conc-text").textContent = data.conclusion;

  const leg = el("phase-legend");
  const addLeg = (cls, text, star) => {{
    const item = document.createElement("span");
    item.className = "leg-item";
    if (star) {{
      const s = document.createElement("span");
      s.textContent = "★";
      s.style.color = "#d97706";
      s.style.fontWeight = "700";
      item.appendChild(s);
    }} else {{
      const sw = document.createElement("span");
      sw.className = cls;
      item.appendChild(sw);
    }}
    const txt = document.createElement("span");
    txt.textContent = text;
    item.appendChild(txt);
    leg.appendChild(item);
  }};
  addLeg("sw-solid", ui.legend_valid, false);
  addLeg("sw-dashed", ui.legend_invalid, false);
  addLeg("sw-diamond", ui.legend_bifurcation, false);
  addLeg("", ui.legend_prediction, true);

  const branchColors = data.branches.map((b, i) =>
    b.valid ? VALID_COLORS[i % VALID_COLORS.length] : INVALID_COLORS[i % INVALID_COLORS.length]
  );

  let activeBranchIdx = Math.max(0, data.branches.findIndex(b => b.valid));
  let activePointIdx = 0;
  let dragging = false;

  const branchIndexById = new Map(data.branches.map((b, i) => [b.id, i]));

  const phaseCoords = [];
  for (const b of data.branches) {{
    for (const pt of b.points) phaseCoords.push(pt.param);
  }}
  phaseCoords.push(data.student_prediction_marker.param);
  for (const bf of data.bifurcations) phaseCoords.push(bf.param);

  let pXmin = Math.min(...phaseCoords.map(c => c[0]));
  let pXmax = Math.max(...phaseCoords.map(c => c[0]));
  let pYmin = Math.min(...phaseCoords.map(c => c[1]));
  let pYmax = Math.max(...phaseCoords.map(c => c[1]));
  if (pXmin === pXmax) {{ pXmin -= 1; pXmax += 1; }}
  if (pYmin === pYmax) {{ pYmin -= 1; pYmax += 1; }}
  const pxPad = (pXmax - pXmin) * 0.1;
  const pyPad = (pYmax - pYmin) * 0.12;
  pXmin -= pxPad; pXmax += pxPad; pYmin -= pyPad; pYmax += pyPad;

  const PW = 600, PH = 380;
  const pad = {{ left: 64, right: 28, top: 26, bottom: 48 }};
  const plotW = PW - pad.left - pad.right;
  const plotH = PH - pad.top - pad.bottom;
  const toPhaseX = x => pad.left + ((x - pXmin) / (pXmax - pXmin)) * plotW;
  const toPhaseY = y => pad.top + plotH - ((y - pYmin) / (pYmax - pYmin)) * plotH;

  function computeStateBounds() {{
    const xs = [], ys = [];
    const pushXY = (x, y) => {{
      if (typeof x === "number" && Number.isFinite(x) && typeof y === "number" && Number.isFinite(y)) {{
        xs.push(x); ys.push(y);
      }}
    }};
    for (const b of data.branches) {{
      for (const pt of b.points) {{
        const st = pt.state || {{}};
        if (Array.isArray(st.particles)) {{
          for (const p of st.particles) {{
            if (p && typeof p === "object") {{
              if (Array.isArray(p.pos) && p.pos.length >= 2) pushXY(p.pos[0], p.pos[1]);
              else pushXY(p.x, p.y);
            }}
          }}
        }}
        if (Array.isArray(st.vectors)) {{
          for (const v of st.vectors) {{
            if (!v || typeof v !== "object") continue;
            const orig = Array.isArray(v.origin) ? v.origin : Array.isArray(v.start) ? v.start : Array.isArray(v.from) ? v.from : [v.x ?? 0, v.y ?? 0];
            pushXY(orig[0], orig[1]);
            if (Array.isArray(v.end) && v.end.length >= 2) pushXY(v.end[0], v.end[1]);
            else if (Array.isArray(v.to) && v.to.length >= 2) pushXY(v.to[0], v.to[1]);
            else {{
              const dx = v.dx ?? v.vx ?? 0, dy = v.dy ?? v.vy ?? 0;
              pushXY((orig[0] || 0) + dx, (orig[1] || 0) + dy);
            }}
          }}
        }}
      }}
    }}
    if (!xs.length) return null;
    let xmin = Math.min(...xs, 0), xmax = Math.max(...xs, 0);
    let ymin = Math.min(...ys, 0), ymax = Math.max(...ys, 0);
    if (xmin === xmax) {{ xmin -= 1; xmax += 1; }}
    if (ymin === ymax) {{ ymin -= 1; ymax += 1; }}
    const dx = (xmax - xmin) * 0.16, dy = (ymax - ymin) * 0.18;
    return {{ xmin: xmin - dx, xmax: xmax + dx, ymin: ymin - dy, ymax: ymax + dy }};
  }}
  const stateBounds = computeStateBounds();

  function renderBranchButtons() {{
    const holder = el("branch-tabs");
    holder.replaceChildren();
    const lbl = document.createElement("span");
    lbl.className = "muted";
    lbl.textContent = ui.branches_label + ":";
    holder.appendChild(lbl);
    data.branches.forEach((b, idx) => {{
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "branch-btn" + (idx === activeBranchIdx ? " active" : "");
      const dot = document.createElement("span");
      dot.style.width = "10px";
      dot.style.height = "10px";
      dot.style.borderRadius = "999px";
      dot.style.background = branchColors[idx];
      btn.appendChild(dot);
      const name = document.createElement("span");
      name.textContent = b.label;
      btn.appendChild(name);
      const badge = document.createElement("span");
      badge.className = "branch-tag " + (b.valid ? "tag-valid" : "tag-invalid");
      badge.textContent = b.valid ? ui.valid_badge : ui.invalid_badge;
      btn.appendChild(badge);
      btn.addEventListener("click", () => selectBranch(idx, 0));
      holder.appendChild(btn);
    }});
  }}

  function selectBranch(branchIdx, preferredPointIdx) {{
    activeBranchIdx = Math.max(0, Math.min(data.branches.length - 1, branchIdx));
    const pts = data.branches[activeBranchIdx].points;
    activePointIdx = Math.max(0, Math.min(pts.length - 1, preferredPointIdx ?? 0));
    renderAll();
  }}

  function nearestPointOnBranch(branchIdx, svgX, svgY) {{
    const pts = data.branches[branchIdx].points;
    let bestIdx = 0, bestD2 = Infinity;
    for (let i = 0; i < pts.length; i++) {{
      const dx = toPhaseX(pts[i].param[0]) - svgX;
      const dy = toPhaseY(pts[i].param[1]) - svgY;
      const d2 = dx * dx + dy * dy;
      if (d2 < bestD2) {{ bestD2 = d2; bestIdx = i; }}
    }}
    return {{ idx: bestIdx, d2: bestD2 }};
  }}

  function clientToSvg(clientX, clientY) {{
    const rect = phaseSvg.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return {{ x: pad.left, y: pad.top }};
    return {{
      x: ((clientX - rect.left) / rect.width) * PW,
      y: ((clientY - rect.top) / rect.height) * PH
    }};
  }}

  function renderPhaseSvg() {{
    phaseSvg.replaceChildren();
    svgEl("rect", {{ x: pad.left, y: pad.top, width: plotW, height: plotH, fill: "#ffffff", stroke: "#cbd5e1", "stroke-width": 1 }}, phaseSvg);

    for (let t = 0; t <= 4; t++) {{
      const frac = t / 4;
      const gx = pad.left + frac * plotW;
      const gy = pad.top + plotH - frac * plotH;
      const xv = pXmin + frac * (pXmax - pXmin);
      const yv = pYmin + frac * (pYmax - pYmin);
      svgEl("line", {{ x1: gx, y1: pad.top, x2: gx, y2: pad.top + plotH, stroke: "#eef2f7", "stroke-width": 1 }}, phaseSvg);
      svgEl("line", {{ x1: pad.left, y1: gy, x2: pad.left + plotW, y2: gy, stroke: "#eef2f7", "stroke-width": 1 }}, phaseSvg);
      const xt = svgEl("text", {{ x: gx, y: pad.top + plotH + 17, "text-anchor": "middle", fill: "#64748b", "font-size": 11 }}, phaseSvg);
      xt.textContent = fmt(xv);
      const yt = svgEl("text", {{ x: pad.left - 8, y: gy + 4, "text-anchor": "end", fill: "#64748b", "font-size": 11 }}, phaseSvg);
      yt.textContent = fmt(yv);
    }}

    const xl = svgEl("text", {{ x: pad.left + plotW / 2, y: PH - 10, "text-anchor": "middle", fill: "#334155", "font-size": 12, "font-weight": 600 }}, phaseSvg);
    xl.textContent = data.param_axes.x_label;
    const yl = svgEl("text", {{ x: 16, y: pad.top + plotH / 2, "text-anchor": "middle", fill: "#334155", "font-size": 12, "font-weight": 600, transform: "rotate(-90 16 " + (pad.top + plotH / 2) + ")" }}, phaseSvg);
    yl.textContent = data.param_axes.y_label;

    const order = data.branches.map((_, i) => i).sort((a, b) => Number(data.branches[a].valid) - Number(data.branches[b].valid));
    for (const idx of order) {{
      const b = data.branches[idx];
      const isAct = idx === activeBranchIdx;
      const color = branchColors[idx];
      const d = b.points.map((pt, j) => (j === 0 ? "M " : " L ") + toPhaseX(pt.param[0]).toFixed(2) + " " + toPhaseY(pt.param[1]).toFixed(2)).join("");
      if (b.points.length > 1) {{
        if (isAct) {{
          svgEl("path", {{ d, fill: "none", stroke: color, "stroke-width": 8, opacity: 0.16, "stroke-linecap": "round" }}, phaseSvg);
        }}
        const pathAttrs = {{
          d,
          fill: "none",
          stroke: color,
          "stroke-width": isAct ? 3.2 : 2.2,
          opacity: isAct ? 1 : 0.72,
          "stroke-linecap": "round",
          "stroke-linejoin": "round"
        }};
        if (!b.valid) pathAttrs["stroke-dasharray"] = "7 5";
        svgEl("path", pathAttrs, phaseSvg);
        const hit = svgEl("path", {{ d, fill: "none", stroke: "transparent", "stroke-width": 16, style: "cursor:pointer" }}, phaseSvg);
        hit.addEventListener("pointerdown", ev => {{
          ev.stopPropagation();
          const pos = clientToSvg(ev.clientX, ev.clientY);
          const near = nearestPointOnBranch(idx, pos.x, pos.y);
          dragging = true;
          selectBranch(idx, near.idx);
        }});
      }}
      b.points.forEach((pt, pIdx) => {{
        const cx = toPhaseX(pt.param[0]), cy = toPhaseY(pt.param[1]);
        const dot = svgEl("circle", {{
          cx, cy, r: isAct ? 4.2 : 3.2,
          fill: b.valid ? color : "#ffffff",
          stroke: color,
          "stroke-width": 2,
          style: "cursor:pointer"
        }}, phaseSvg);
        dot.addEventListener("pointerdown", ev => {{
          ev.stopPropagation();
          dragging = true;
          selectBranch(idx, pIdx);
        }});
      }});
    }}

    for (const bf of data.bifurcations) {{
      const bx = toPhaseX(bf.param[0]), by = toPhaseY(bf.param[1]);
      const g = svgEl("g", {{ style: "cursor:pointer" }}, phaseSvg);
      svgEl("polygon", {{
        points: `${{bx}},${{by - 8}} ${{bx + 8}},${{by}} ${{bx}},${{by + 8}} ${{bx - 8}},${{by}}`,
        fill: "#f59e0b", stroke: "#78350f", "stroke-width": 1.8
      }}, g);
      const lbl = svgEl("text", {{ x: bx + 11, y: by + 4, fill: "#78350f", "font-size": 11.5, "font-weight": 700 }}, g);
      lbl.textContent = bf.label;
      g.addEventListener("pointerdown", ev => {{
        ev.stopPropagation();
        let nextBranch = (activeBranchIdx + 1) % data.branches.length;
        if (Array.isArray(bf.branch_ids) && bf.branch_ids.length) {{
          const candidates = bf.branch_ids.map(id => branchIndexById.get(id)).filter(i => i !== undefined);
          if (candidates.length) {{
            const curPos = candidates.indexOf(activeBranchIdx);
            nextBranch = candidates[(curPos + 1) % candidates.length];
          }}
        }}
        const near = nearestPointOnBranch(nextBranch, bx, by);
        selectBranch(nextBranch, near.idx);
      }});
    }}

    const mx = toPhaseX(mp[0]), my = toPhaseY(mp[1]);
    const starPts = [];
    for (let k = 0; k < 10; k++) {{
      const ang = -Math.PI / 2 + k * Math.PI / 5;
      const rad = k % 2 === 0 ? 10.5 : 4.6;
      starPts.push((mx + rad * Math.cos(ang)).toFixed(2) + "," + (my + rad * Math.sin(ang)).toFixed(2));
    }}
    svgEl("polygon", {{ points: starPts.join(" "), fill: "#fbbf24", stroke: "#92400e", "stroke-width": 1.6 }}, phaseSvg);
    const starLbl = svgEl("text", {{ x: mx + 12, y: my - 8, fill: "#92400e", "font-size": 11.5, "font-weight": 700 }}, phaseSvg);
    starLbl.textContent = "★ " + data.student_prediction_marker.label;

    const curPt = data.branches[activeBranchIdx].points[activePointIdx];
    const ax = toPhaseX(curPt.param[0]), ay = toPhaseY(curPt.param[1]);
    const activeColor = branchColors[activeBranchIdx];
    svgEl("circle", {{ cx: ax, cy: ay, r: 10, fill: "none", stroke: activeColor, "stroke-width": 2, opacity: 0.45 }}, phaseSvg);
    svgEl("circle", {{ cx: ax, cy: ay, r: 5.5, fill: activeColor, stroke: "#ffffff", "stroke-width": 2 }}, phaseSvg);
  }}

  function renderStateAndPanels() {{
    const branch = data.branches[activeBranchIdx];
    const pt = branch.points[activePointIdx];
    const st = pt.state || {{}};

    const slider = el("point-slider");
    slider.max = String(Math.max(0, branch.points.length - 1));
    slider.value = String(activePointIdx);
    el("point-coord").textContent = "(" + fmt(pt.param[0]) + ", " + fmt(pt.param[1]) + ")";

    const withinTol = Math.abs(pt.invariant_residual) <= data.tolerance;
    const isOk = branch.valid && withinTol;
    const badge = el("status-badge");
    badge.className = "status-pill " + (isOk ? "status-ok" : "status-bad");
    badge.textContent = isOk ? ui.status_valid : ui.status_invalid;

    el("assumption-note").textContent = branch.assumption_note;

    const absR = Math.abs(pt.invariant_residual);
    const ratio = absR / data.tolerance;
    const pct = ratio <= 1 ? (ratio * 50) : Math.min(100, 50 + 50 * (1 - 1 / (1 + Math.log10(ratio + 1))));
    const fill = el("meter-fill");
    fill.style.width = Math.max(2, pct).toFixed(1) + "%";
    fill.style.backgroundColor = isOk ? "#16a34a" : "#dc2626";
    el("residual-readout").textContent = ui.residual_readout
      .replace("{{res}}", fmt(absR))
      .replace("{{tol}}", fmt(data.tolerance));

    const particles = Array.isArray(st.particles) ? st.particles : [];
    const vectors = Array.isArray(st.vectors) ? st.vectors : [];
    const bars = Array.isArray(st.bars)
      ? st.bars
      : (st.bars && typeof st.bars === "object"
        ? Object.entries(st.bars).map(([k, v]) => ({{ label: k, value: v }}))
        : []);

    const has2d = (particles.length > 0 || vectors.length > 0) && stateBounds !== null;
    const barRowH = 26;
    const barsH = bars.length ? 22 + bars.length * barRowH : 0;
    const canvasH = has2d ? 210 : (bars.length ? 12 : 120);
    const totalH = canvasH + barsH;
    stateSvg.setAttribute("viewBox", `0 0 540 ${{totalH}}`);
    stateSvg.replaceChildren();

    if (has2d) {{
      const b = stateBounds;
      const sx0 = 36, sy0 = 14, sw = 468, sh = canvasH - 28;
      const mapX = x => sx0 + ((x - b.xmin) / (b.xmax - b.xmin)) * sw;
      const mapY = y => sy0 + sh - ((y - b.ymin) / (b.ymax - b.ymin)) * sh;
      svgEl("rect", {{ x: sx0, y: sy0, width: sw, height: sh, fill: "#ffffff", stroke: "#cbd5e1", "stroke-width": 1, rx: 6 }}, stateSvg);
      if (b.xmin <= 0 && 0 <= b.xmax) {{
        const ox = mapX(0);
        svgEl("line", {{ x1: ox, y1: sy0, x2: ox, y2: sy0 + sh, stroke: "#e2e8f0", "stroke-width": 1 }}, stateSvg);
      }}
      if (b.ymin <= 0 && 0 <= b.ymax) {{
        const oy = mapY(0);
        svgEl("line", {{ x1: sx0, y1: oy, x2: sx0 + sw, y2: oy, stroke: "#e2e8f0", "stroke-width": 1 }}, stateSvg);
      }}

      const defs = svgEl("defs", {{}}, stateSvg);
      vectors.forEach((v, vIdx) => {{
        if (!v || typeof v !== "object") return;
        const vColor = v.color || (branch.valid ? "#0369a1" : "#dc2626");
        const mid = "arrow-" + vIdx;
        const marker = svgEl("marker", {{ id: mid, viewBox: "0 0 10 10", refX: 8, refY: 5, markerWidth: 6, markerHeight: 6, orient: "auto-start-reverse" }}, defs);
        svgEl("path", {{ d: "M 0 1 L 10 5 L 0 9 z", fill: vColor }}, marker);
        const orig = Array.isArray(v.origin) ? v.origin : Array.isArray(v.start) ? v.start : Array.isArray(v.from) ? v.from : [v.x ?? 0, v.y ?? 0];
        let ex, ey;
        if (Array.isArray(v.end) && v.end.length >= 2) {{ ex = v.end[0]; ey = v.end[1]; }}
        else if (Array.isArray(v.to) && v.to.length >= 2) {{ ex = v.to[0]; ey = v.to[1]; }}
        else {{ ex = (orig[0] || 0) + (v.dx ?? v.vx ?? 0); ey = (orig[1] || 0) + (v.dy ?? v.vy ?? 0); }}
        const x1 = mapX(orig[0] || 0), y1 = mapY(orig[1] || 0), x2 = mapX(ex), y2 = mapY(ey);
        svgEl("line", {{ x1, y1, x2, y2, stroke: vColor, "stroke-width": 2.6, "marker-end": `url(#${{mid}})` }}, stateSvg);
        if (v.label) {{
          const vt = svgEl("text", {{ x: (x1 + x2) / 2 + 6, y: (y1 + y2) / 2 - 6, fill: vColor, "font-size": 11.5, "font-weight": 700 }}, stateSvg);
          vt.textContent = String(v.label);
        }}
      }});

      for (const p of particles) {{
        if (!p || typeof p !== "object") continue;
        const px = Array.isArray(p.pos) ? p.pos[0] : p.x;
        const py = Array.isArray(p.pos) ? p.pos[1] : p.y;
        if (typeof px !== "number" || typeof py !== "number") continue;
        const cx = mapX(px), cy = mapY(py);
        const pColor = p.color || (branch.valid ? "#0f766e" : "#dc2626");
        if (Array.isArray(p.trail) && p.trail.length > 1) {{
          const tPts = p.trail.filter(q => Array.isArray(q) && q.length >= 2).map(q => mapX(q[0]).toFixed(1) + "," + mapY(q[1]).toFixed(1)).join(" ");
          if (tPts) svgEl("polyline", {{ points: tPts, fill: "none", stroke: pColor, "stroke-width": 1.4, opacity: 0.45 }}, stateSvg);
        }}
        svgEl("circle", {{ cx, cy, r: typeof p.r === "number" ? Math.max(3, Math.min(18, p.r)) : 7, fill: pColor, stroke: "#ffffff", "stroke-width": 2 }}, stateSvg);
        if (p.label) {{
          const ptLbl = svgEl("text", {{ x: cx + 10, y: cy + 4, fill: "#0f172a", "font-size": 11.5, "font-weight": 600 }}, stateSvg);
          ptLbl.textContent = String(p.label);
        }}
      }}
    }} else if (!bars.length) {{
      const msg = svgEl("text", {{ x: 270, y: 64, "text-anchor": "middle", fill: "#64748b", "font-size": 13 }}, stateSvg);
      msg.textContent = ui.numeric_only;
    }}

    if (bars.length) {{
      bars.forEach((bar, idx) => {{
        const y = canvasH + 8 + idx * barRowH;
        const val = typeof bar.value === "number" ? bar.value : Number(bar.value) || 0;
        const bMin = typeof bar.min === "number" ? bar.min : 0;
        const bMax = typeof bar.max === "number" && bar.max > bMin ? bar.max : Math.max(bMin + 1, Math.abs(val) || 1);
        const frac = Math.max(0, Math.min(1, (val - bMin) / (bMax - bMin)));
        const lbl = svgEl("text", {{ x: 18, y: y + 14, fill: "#334155", "font-size": 12, "font-weight": 600 }}, stateSvg);
        lbl.textContent = String(bar.label || "");
        svgEl("rect", {{ x: 150, y: y + 4, width: 270, height: 12, rx: 6, fill: "#e2e8f0" }}, stateSvg);
        svgEl("rect", {{ x: 150, y: y + 4, width: Math.max(4, 270 * frac), height: 12, rx: 6, fill: bar.color || (branch.valid ? "#0f766e" : "#dc2626") }}, stateSvg);
        const vt = svgEl("text", {{ x: 430, y: y + 14, fill: "#0f172a", "font-size": 11.5, "font-family": "ui-monospace,Consolas,monospace" }}, stateSvg);
        vt.textContent = fmt(val) + (bar.unit ? " " + bar.unit : "");
      }});
    }}

    const roGrid = el("readouts-grid");
    roGrid.replaceChildren();
    const roItems = [];
    if (Array.isArray(st.readouts)) {{
      for (const item of st.readouts) {{
        if (item && typeof item === "object") {{
          roItems.push([String(item.label ?? ""), String(typeof item.value === "number" ? fmt(item.value) : (item.value ?? "")) + (item.unit ? " " + item.unit : "")]);
        }}
      }}
    }} else if (st.readouts && typeof st.readouts === "object") {{
      for (const [k, v] of Object.entries(st.readouts)) {{
        roItems.push([k, typeof v === "number" ? fmt(v) : String(v)]);
      }}
    }}
    for (const [k, v] of Object.entries(st)) {{
      if (k === "particles" || k === "vectors" || k === "bars" || k === "readouts") continue;
      if (typeof v === "number" || typeof v === "string" || typeof v === "boolean") {{
        roItems.push([k, typeof v === "number" ? fmt(v) : String(v)]);
      }}
    }}
    for (const [k, v] of roItems) {{
      const tile = document.createElement("div");
      tile.className = "ro-tile";
      const kSpan = document.createElement("span");
      kSpan.className = "ro-key";
      kSpan.textContent = k;
      const vSpan = document.createElement("span");
      vSpan.className = "ro-val";
      vSpan.textContent = v;
      tile.appendChild(kSpan);
      tile.appendChild(vSpan);
      roGrid.appendChild(tile);
    }}
  }}

  function renderAll() {{
    renderBranchButtons();
    renderPhaseSvg();
    renderStateAndPanels();
  }}

  phaseSvg.addEventListener("pointerdown", ev => {{
    dragging = true;
    const pos = clientToSvg(ev.clientX, ev.clientY);
    const near = nearestPointOnBranch(activeBranchIdx, pos.x, pos.y);
    activePointIdx = near.idx;
    renderAll();
  }});
  window.addEventListener("pointermove", ev => {{
    if (!dragging) return;
    const pos = clientToSvg(ev.clientX, ev.clientY);
    const near = nearestPointOnBranch(activeBranchIdx, pos.x, pos.y);
    if (near.idx !== activePointIdx) {{
      activePointIdx = near.idx;
      renderAll();
    }}
  }});
  window.addEventListener("pointerup", () => {{ dragging = false; }});

  el("point-slider").addEventListener("input", ev => {{
    activePointIdx = Number(ev.target.value) || 0;
    renderAll();
  }});
  el("btn-prev").addEventListener("click", () => {{
    activePointIdx = Math.max(0, activePointIdx - 1);
    renderAll();
  }});
  el("btn-next").addEventListener("click", () => {{
    const maxIdx = data.branches[activeBranchIdx].points.length - 1;
    activePointIdx = Math.min(maxIdx, activePointIdx + 1);
    renderAll();
  }});

  renderAll();
}})();
</script>
</body>
</html>
'''
    if _POST_RENDER_EXTERNAL_RE.search(document):
        raise DomainError("EXTERNAL_ASSET_FORBIDDEN", "Rendered lab atlas contains forbidden external URL or '//' sequence.")
    return document.encode("utf-8")


def export_lab_atlas(instance, spec: dict, *, overwrite: bool = False, language: str | None = None) -> dict:
    """Export an offline dual-pane Fold Atlas HTML lab after enforcing all three hard gates."""
    require(isinstance(spec, dict), "LAB_SPEC_INVALID", "Lab export spec must be a JSON object.")
    for field_name in ("course_id", "activity_id", "slug", "title", "question_prompt"):
        require(_nonempty_str(spec.get(field_name)), "LAB_SPEC_INVALID", f"Missing or empty spec field: {field_name}.")

    _scan_strings(spec, "spec")
    course_id = spec["course_id"]
    activity_id = spec["activity_id"]
    slug = spec["slug"]

    store = Journal(instance)
    with store._lock():
        state = store._read_locked()[0]
        get(state, "course", course_id)
        activity = get(state, "activity", activity_id, False)
        if activity is not None:
            require(
                activity.get("course_id") == course_id,
                "LAB_SPEC_INVALID",
                "Target activity does not belong to spec['course_id'].",
            )

        prediction_text = _resolve_prediction(state, course_id, spec)
        tolerance, marker, branches, bifurcations = _validate_spec_and_invariants(spec)

        explicit_lang = language if language is not None else spec.get("language")
        render_language = resolve_language(state, explicit_lang)["language"]
        ui = _UI_TEXT[render_language]

        labs_dir, target, manifest_path = _lab_paths(store, course_id, activity_id, slug)
        _safe_target(target)
        _safe_target(manifest_path)

        payload = {
            "course_id": course_id,
            "activity_id": activity_id,
            "slug": slug,
            "title": spec["title"].strip(),
            "question_prompt": spec["question_prompt"].strip(),
            "prediction_ref": deepcopy(spec["prediction_ref"]),
            "prediction_text": prediction_text,
            "student_prediction_marker": marker,
            "tolerance": tolerance,
            "param_axes": _param_axes(spec, ui),
            "branches": branches,
            "bifurcations": bifurcations,
            "conclusion": _simulation_conclusion(spec, branches, ui),
        }

        html_bytes = _render_html(payload, ui, render_language)
        html_sha = _sha(html_bytes)
        spec_sha = _sha(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False))

        filename = f"{slug}.html"
        old_html = target.read_bytes() if target.exists() else None
        old_manifest_bytes = manifest_path.read_bytes() if manifest_path.exists() else None

        manifest_data = {}
        previous_files = {}
        previous_labs = {}
        if old_manifest_bytes is not None:
            try:
                manifest_data = parse_json(old_manifest_bytes)
                require(
                    isinstance(manifest_data, dict)
                    and manifest_data.get("schema") == "t2ag.lab-atlas-manifest.v1"
                    and isinstance(manifest_data.get("files"), dict),
                    "LAB_EXPORT_CONFLICT",
                    "Existing .lab-manifest.json has an unexpected format.",
                )
                previous_files = dict(manifest_data["files"])
                if isinstance(manifest_data.get("labs"), dict):
                    previous_labs = dict(manifest_data["labs"])
            except DomainError as exc:
                if not overwrite:
                    raise DomainError(
                        "LAB_EXPORT_CONFLICT",
                        "Existing .lab-manifest.json could not be verified; pass overwrite=True to replace.",
                    ) from exc
                manifest_data = {}
                previous_files = {}
                previous_labs = {}

        for existing_name in previous_files:
            if existing_name.lower() == filename.lower() and existing_name != filename and not overwrite:
                raise DomainError(
                    "LAB_EXPORT_CONFLICT",
                    "A case-colliding lab export already exists in this directory.",
                    {"existing": existing_name, "requested": filename},
                )

        overwritten = False
        if old_html is not None:
            existing_sha = _sha(old_html)
            recorded_sha = previous_files.get(filename)
            if existing_sha != recorded_sha:
                if not overwrite:
                    raise DomainError(
                        "LAB_EXPORT_CONFLICT",
                        "Target lab HTML has manual edits or is unmanaged; preserve existing file or pass overwrite=True.",
                        {"path": str(target)},
                    )
                overwritten = existing_sha != html_sha

        updated_files = {**previous_files, filename: html_sha}
        updated_labs = {
            **previous_labs,
            slug: {
                "file": filename,
                "sha256": html_sha,
                "spec_sha256": spec_sha,
                "prediction_ref": deepcopy(spec["prediction_ref"]),
                "render_language": render_language,
            },
        }
        new_manifest_obj = {
            "schema": "t2ag.lab-atlas-manifest.v1",
            "course_id": course_id,
            "activity_id": activity_id,
            "files": updated_files,
            "labs": updated_labs,
        }
        new_manifest_bytes = (json.dumps(new_manifest_obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")

        html_written = _atomic_write_bytes(store, target, html_bytes, old_html)
        manifest_written = _atomic_write_bytes(store, manifest_path, new_manifest_bytes, old_manifest_bytes)

        return {
            "ok": True,
            "path": str(target),
            "manifest_path": str(manifest_path),
            "relative_path": target.relative_to(store.root).as_posix(),
            "course_id": course_id,
            "activity_id": activity_id,
            "slug": slug,
            "sha256": html_sha,
            "spec_sha256": spec_sha,
            "updated": html_written or manifest_written,
            "overwritten": overwritten,
            "prediction_ref": deepcopy(spec["prediction_ref"]),
            "prediction_text": prediction_text,
            "tolerance": tolerance,
            "branch_count": len(branches),
            "valid_branch_count": sum(1 for b in branches if b["valid"]),
            "invalid_branch_count": sum(1 for b in branches if not b["valid"]),
            "render_language": render_language,
            "saved_facts_changed": False,
        }
