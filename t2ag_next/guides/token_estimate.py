"""Offline planning scenarios. Estimates never become observed campaign usage."""
from __future__ import annotations

from math import ceil, floor, isfinite
from pathlib import Path
from typing import NotRequired, TypedDict

from t2ag_next.core.model import require


class ScopeAnchor(TypedDict):
    anchor_kind: str
    anchor_id: str
    sub_ref: NotRequired[str]
    mode_tag: NotRequired[str]
    ext: NotRequired[dict]


CORPORA = ("chinese_teaching", "latex_math", "json", "code", "mixed")
PHASES = ("opening_source", "handout_guided", "stepwise_qa", "after_class_discussion", "closing_review")
GRADES = ("exact", "estimated", "unknown")
USAGE_FIELDS = ("input_tokens", "output_tokens", "cached_input_tokens", "reasoning_tokens")


def _range(value, name):
    require(isinstance(value, list) and len(value) == 2
            and all(type(x) is int and x >= 0 for x in value)
            and value[0] <= value[1], "TOKEN_RANGE",
            f"{name} must be [low, high] nonnegative integers.")
    return value


def _add(left, right):
    return [left[0] + right[0], left[1] + right[1]]


def _multiply(left, right):
    return [left[0] * right[0], left[1] * right[1]]


def _density(calibration, corpus):
    if calibration is None:
        return None
    require(isinstance(calibration, dict) and type(calibration.get("schema_version")) is int
            and calibration["schema_version"] == 1
            and isinstance(calibration.get("density"), dict),
            "TOKEN_CALIBRATION", "Use a W-F2a calibration v1 object.")
    if corpus is None:
        return None
    entry = calibration["density"].get(corpus, {})
    require(isinstance(entry, dict) and isinstance(entry.get("exact", {}), dict),
            "TOKEN_CALIBRATION", "A corpus density must contain a separate exact object.")
    exact = entry.get("exact", {})
    if exact.get("status") != "exact":
        return None
    samples = exact.get("sample_count")
    metrics = exact.get("tokens_per_utf8_byte")
    require(type(samples) is int and samples > 0 and isinstance(metrics, dict),
            "TOKEN_CALIBRATION", "Exact density needs a positive matched sample count and statistics.")
    lower, upper = metrics.get("min"), metrics.get("max")
    require(all(type(value) in (int, float) and isfinite(value) and value >= 0 for value in (lower, upper))
            and lower <= upper, "TOKEN_CALIBRATION", "Density statistics require nonnegative min and max.")
    return lower, upper, samples


def text_estimate(text, *, corpus=None, calibration=None):
    """A deliberately loose byte-density scenario, not a tokenizer or bound."""
    size = len(text.encode("utf-8"))
    require(corpus is None or corpus in CORPORA, "TOKEN_CORPUS", "Unknown token corpus.")
    density = _density(calibration, corpus)
    if density is not None:
        lower, upper, samples = density
        return {"characters": len(text), "utf8_bytes": size,
                "tokens": [floor(size * lower), ceil(size * upper)],
                "method": "range_matched_sample_density", "confidence": "sample_based",
                "exact": False, "status": "estimated", "corpus": corpus, "sample_count": samples}
    report = {"characters": len(text), "utf8_bytes": size,
            "tokens": [(size + 5) // 6, size],
            "method": "heuristic_utf8_bytes_per_token_1_to_6",
            "confidence": "uncalibrated", "exact": False}
    if corpus is not None or calibration is not None:
        report.update(status="estimated", corpus=corpus, sample_count=0)
    return report


def estimate(plan, *, base_dir=Path("."), calibration=None):
    require(isinstance(plan, dict) and set(plan) <= {"stages", "budget_tokens", "calibration"},
            "TOKEN_PLAN", "Plan accepts stages, budget_tokens and calibration.")
    if calibration is None:
        calibration = plan.get("calibration")
    _density(calibration, None)
    stages = plan.get("stages")
    require(isinstance(stages, list) and bool(stages), "TOKEN_PLAN", "Supply at least one stage.")
    rows, unknowns = [], []
    input_total, output_total, calls_total, cached_total = [0, 0], [0, 0], [0, 0], [0, 0]
    v2 = calibration is not None
    cache_unknown = False
    cache_declared = False
    for index, stage in enumerate(stages):
        prefix = f"stages[{index}]"
        require(isinstance(stage, dict) and set(stage) <= {
            "name", "calls", "files", "text", "input_tokens", "input_basis",
            "additional_input_tokens", "output_tokens", "corpus", "history_turns", "fanout",
            "cached_input_per_call"}, "TOKEN_STAGE",
            f"{prefix}: unknown stage field or invalid object.")
        name = stage.get("name")
        require(isinstance(name, str) and bool(name.strip()), "TOKEN_STAGE", f"{prefix}.name is required.")
        calls = _range(stage.get("calls", [1, 1]), f"{prefix}.calls")
        # A stage contains all calls across its agents. Parallel work still costs tokens.
        require(calls[1] > 0, "TOKEN_RANGE", f"{prefix}.calls must include a possible call.")
        advanced = bool(stage.keys() & {"corpus", "history_turns", "fanout", "cached_input_per_call"})
        v2 = v2 or advanced
        fanout = _range(stage.get("fanout", [1, 1]), f"{prefix}.fanout")
        require(fanout[1] > 0, "TOKEN_RANGE", f"{prefix}.fanout must include a possible agent.")
        history = stage.get("history_turns", [[0, 0]])
        require(isinstance(history, list) and bool(history), "TOKEN_STAGE",
                f"{prefix}.history_turns must contain one input increment range per turn.")
        history = [_range(delta, f"{prefix}.history_turns") for delta in history]
        corpus = stage.get("corpus")
        selectors = [key for key in ("files", "text", "input_tokens") if key in stage]
        require(len(selectors) == 1, "TOKEN_STAGE", f"{prefix}: choose files, text or input_tokens.")
        if selectors[0] == "input_tokens":
            require(corpus is None, "TOKEN_STAGE", "corpus belongs to text or files.")
            known = _range(stage["input_tokens"], f"{prefix}.input_tokens")
            basis = stage.get("input_basis")
            require(isinstance(basis, str) and bool(basis.strip()), "TOKEN_BASIS",
                    f"{prefix}.input_basis must describe the measurement or assumption.")
            detail = {"method": "supplied_token_scenario", "basis": basis, "tokens": known}
        else:
            require("input_basis" not in stage, "TOKEN_STAGE", "input_basis belongs to input_tokens.")
            if selectors[0] == "files":
                files = stage["files"]
                require(isinstance(files, list) and bool(files)
                        and all(isinstance(p, str) and bool(p) for p in files),
                        "TOKEN_FILES", f"{prefix}.files must name UTF-8 text files.")
                # Count each file separately; do not export its body or walk directories.
                parts = [text_estimate((Path(base_dir) / path).read_text(encoding="utf-8-sig"),
                                       corpus=corpus, calibration=calibration)
                         for path in files]
                detail = {**parts[0], "file_count": len(parts),
                          "characters": sum(p["characters"] for p in parts),
                          "utf8_bytes": sum(p["utf8_bytes"] for p in parts),
                          "tokens": [sum(p["tokens"][i] for p in parts) for i in (0, 1)]}
            else:
                require(isinstance(stage["text"], str), "TOKEN_TEXT", f"{prefix}.text must be text.")
                detail = text_estimate(stage["text"], corpus=corpus, calibration=calibration)
            known = detail["tokens"]
        extra = stage.get("additional_input_tokens")
        output = stage.get("output_tokens")
        missing = []
        if extra is None:
            missing.append("additional_input_tokens")
        else:
            extra = _range(extra, f"{prefix}.additional_input_tokens")
        if output is None:
            missing.append("output_tokens")
        else:
            output = _range(output, f"{prefix}.output_tokens")
        per_call_input = _add(known, extra or [0, 0])
        calls_per_turn = _multiply(calls, fanout)
        all_calls = _multiply(calls_per_turn, [len(history), len(history)])
        cumulative_history, input_over_turns = [0, 0], [0, 0]
        for delta in history:
            cumulative_history = _add(cumulative_history, delta)
            input_over_turns = _add(input_over_turns, _add(per_call_input, cumulative_history))
        inputs = _multiply(input_over_turns, calls_per_turn)
        outputs = _multiply(output or [0, 0], all_calls)
        input_total = _add(input_total, inputs)
        output_total = _add(output_total, outputs)
        calls_total = _add(calls_total, all_calls)
        unknowns.extend(f"{prefix} ({name}).{field}" for field in missing)
        row = {"name": name, "calls": all_calls, "known_input_per_call": detail,
                     "additional_input_per_call": extra, "output_per_call": output,
                     "modeled_input_tokens": inputs, "modeled_output_tokens": outputs,
                     "modeled_total_tokens": _add(inputs, outputs), "unknown": missing}
        cached = stage.get("cached_input_per_call")
        cache_unknown = cache_unknown or cached is None
        if cached is not None:
            cached = _range(cached, f"{prefix}.cached_input_per_call")
            minimum_turn_input = _add(per_call_input, history[0])
            require(all(cached[i] <= minimum_turn_input[i] for i in (0, 1)),
                    "TOKEN_CACHE_SUBSET", "Cached input must fit within the declared input scenario.")
            cached_total = _add(cached_total, _multiply(cached, all_calls))
            cache_declared = True
        if advanced or calibration is not None:
            row.update(status="estimated", corpus=corpus, history_turn_count=len(history), fanout=fanout,
                       modeled_cached_input_tokens=_multiply(cached, all_calls) if cached is not None else None)
        rows.append(row)
    total = _add(input_total, output_total)
    budget = plan.get("budget_tokens")
    budget_status = "not_set"
    if budget is not None:
        require(type(budget) is int and budget > 0, "TOKEN_BUDGET", "budget_tokens must be a positive integer.")
        if total[0] > budget:
            budget_status = "estimated_over_budget"
        elif total[1] > budget:
            budget_status = "may_exceed"
        elif unknowns:
            budget_status = "unknown_remaining_usage"
        else:
            budget_status = "within_declared_scenario"
    report = {"schema": "t2ag.token-estimate.v1", "kind": "planning_estimate", "observed": False, "write": False,
            "coverage": "partial" if unknowns else "declared_scenario",
            "stages": rows, "calls": calls_total, "modeled_input_tokens": input_total,
            "modeled_output_tokens": output_total, "modeled_total_tokens": total,
            "unknown": unknowns, "budget_tokens": budget, "budget_status": budget_status,
            "currency_cost": None,
            "notes": [
                "Ranges are planning scenarios, not statistical confidence intervals or guaranteed bounds.",
                "Unknown fields are excluded from modeled subtotals; they are not zero usage.",
                "Include host instructions, tool schemas/results, growing history, images and files when known.",
                "Count every model call, including all agents, repeated context and retries.",
                "Cached input is part of input; reasoning is part of output. Do not add either twice.",
                "This offline command does not observe host usage, call a provider, enforce a budget or infer subscription resets."
            ]}
    if v2:
        report.update(schema="t2ag.token-estimate.v2", status="estimated",
                      modeled_cached_input_tokens=cached_total if cache_declared else None,
                      cache_coverage="partial" if cache_unknown and cache_declared else
                      "unknown" if cache_unknown else "declared_scenario")
    return report


def _cost_usage(usage):
    require(isinstance(usage, dict) and usage.get("status") in GRADES,
            "COST_USAGE", "Usage status must be exact, estimated or unknown.")
    grade = usage["status"]
    values = {key: usage.get(key) for key in USAGE_FIELDS}
    if grade == "unknown":
        require(all(value is None for value in values.values()), "COST_USAGE",
                "Unknown usage carries no numeric counts.")
        return values
    if grade == "exact":
        require(all(isinstance(usage.get(key), str) and bool(usage[key].strip())
                    for key in ("source", "evidence_ref")),
                "COST_USAGE", "Exact usage requires a source and an evidence_ref.")
        require(all(value is None or (type(value) is int and value >= 0) for value in values.values()),
                "COST_USAGE", "Exact counters must be nonnegative integers.")
        values = {key: [value, value] if value is not None else None for key, value in values.items()}
    else:
        values = {key: _range(value, key) if value is not None else None for key, value in values.items()}
    require(values["input_tokens"] is not None and values["output_tokens"] is not None,
            "COST_USAGE", "Supply both input and output for exact or estimated usage; use unknown for missing totals.")
    for subset, total in (("cached_input_tokens", "input_tokens"), ("reasoning_tokens", "output_tokens")):
        require(values[subset] is None or all(values[subset][index] <= values[total][index] for index in (0, 1)),
                "COST_USAGE", "Cache and reasoning counts are subsets of their respective totals.")
    return values


def _cost_totals(rows):
    report = {}
    for grade in GRADES:
        group = [row for row in rows if row["usage"]["status"] == grade]
        units = [row["confirmed_units"] for row in group]
        confirmed = sum(units) if group and None not in units else None
        if confirmed is not None and group[0]["anchor"]["anchor_kind"] == "lesson_block":
            confirmed = len({row["anchor"]["anchor_id"] for row in group if row["confirmed_units"]})
        summary = {"record_count": len(group), "confirmed_units": confirmed}
        for key in USAGE_FIELDS:
            values = [row["counts"][key] for row in group]
            if values and None not in values:
                interval = [sum(value[i] for value in values) for i in (0, 1)]
                summary[key] = interval[0] if grade == "exact" else interval
            else:
                summary[key] = None
        inputs, outputs = summary["input_tokens"], summary["output_tokens"]
        total = None if inputs is None else inputs + outputs if grade == "exact" else _add(inputs, outputs)
        summary["total_tokens"] = total
        unit_cost = None
        if total is not None and confirmed:
            unit_cost = total / confirmed if grade == "exact" else [bound / confirmed for bound in total]
        summary["tokens_per_confirmed_unit"] = unit_cost
        report[grade] = summary
    return report


def cost_summary_v2(records, *, calibration=None):
    """Summarize caller-supplied costs without opening or changing an instance."""
    require(isinstance(records, list), "COST_RECORDS", "Supply a list of usage records.")
    rows = []
    for record in records:
        require(isinstance(record, dict), "COST_RECORDS", "Each record must be an object.")
        anchor = record.get("anchor")
        require(isinstance(anchor, dict) and all(isinstance(anchor.get(key), str) and bool(anchor[key].strip())
                    for key in ("anchor_kind", "anchor_id")),
                "COST_ANCHOR", "Supply an anchor_kind and an anchor_id.")
        phase = record.get("phase")
        require(phase is None or phase in PHASES, "COST_PHASE", "Use a declared phase or null.")
        units = record.get("confirmed_units")
        require(units is None or (type(units) is int and units >= 0),
                "COST_UNITS", "Confirmed units must be a nonnegative integer or null.")
        require(anchor["anchor_kind"] != "lesson_block" or units in (None, 0, 1),
                "COST_UNITS", "A lesson block record can confirm at most one block.")
        usage = record.get("usage", {"status": "unknown"})
        counts = _cost_usage(usage)
        rows.append({"anchor": dict(anchor), "phase": phase, "usage": dict(usage),
                     "confirmed_units": units, "counts": counts})

    phases = {}
    for phase in PHASES:
        group = [row for row in rows if row["phase"] == phase]
        kinds = dict.fromkeys(row["anchor"]["anchor_kind"] for row in group)
        phases[phase] = {"by_anchor_kind": {kind: _cost_totals(
            [row for row in group if row["anchor"]["anchor_kind"] == kind]) for kind in kinds}}
    calibration_coverage = {}
    if calibration is not None:
        for corpus in CORPORA:
            density = _density(calibration, corpus)
            calibration_coverage[corpus] = {"status": "exact" if density else "unknown",
                                            "sample_count": density[2] if density else 0}
    return {
        "schema": "t2ag.cost-summary.v2", "write": False,
        "records": [{key: value for key, value in row.items() if key != "counts"} for row in rows],
        "phase_cost": phases,
        "teaching_mode_comparison": {phase: phases[phase]["by_anchor_kind"].get("lesson_block", _cost_totals([]))
                                     for phase in ("handout_guided", "stepwise_qa")},
        "unknown_phase_record_count": sum(row["phase"] is None for row in rows),
        "calibration_coverage": calibration_coverage,
        "notes": [
            "Costs are grouped by anchor kind and evidence grade. No combined measured and estimated total.",
            "Counts are observational. Tokens per confirmed unit do not measure teaching effectiveness.",
        ],
    }
