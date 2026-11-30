"""Developer checks for actual error emissions and rule references."""
import ast
import hashlib
import json
from pathlib import Path
import re

from t2ag_next.core.model import parse_json
from t2ag_next.runtime_registry import runtime_paths


KINDS = {"fix_request", "change_route", "refresh_new_request", "retry_unchanged",
         "lookup_first", "ask_learner", "obtain_permission", "continue_degraded", "stop_for_maintenance"}
ACTORS = {"operator", "teacher", "learner", "maintainer"}
BASES = {"request", "stored", "outcome", "environment"}
RETRIES = {"none", "same_request", "new_after_refresh", "after_lookup"}
_EMITTERS = {"DomainError": 0, "require": 1}
_CODE_SHAPE = re.compile(r"[A-Z][A-Z0-9_]+\Z")


def _literal_codes(value):
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return (value.value,)
    if isinstance(value, ast.IfExp):
        left, right = _literal_codes(value.body), _literal_codes(value.orelse)
        if left and right:
            return (*left, *right)
    return ()


def error_sites(package_root):
    """Yield each real require/DomainError call and its AST evidence."""
    package_root = Path(package_root).resolve()
    for relative in sorted(runtime_paths(package_root)):
        path = package_root.parent / relative
        tree = ast.parse(path.read_bytes(), filename=relative)
        functions = [node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
        aliases = {alias.asname: alias.name
                   for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
                   for alias in node.names if alias.name in _EMITTERS and alias.asname}
        for call in ast.walk(tree):
            if isinstance(call, ast.Dict):
                for key, value in zip(call.keys, call.values):
                    if not isinstance(key, ast.Constant) or key.value != "code":
                        continue
                    if (isinstance(value, ast.Call) and getattr(value.func, "id", None) == "getattr"
                            and len(value.args) == 3 and isinstance(value.args[1], ast.Constant)
                            and value.args[1].value == "code"):
                        value = value.args[2]
                    for code in _literal_codes(value):
                        if _CODE_SHAPE.fullmatch(code):
                            function = _enclosing_function(functions, call.lineno)
                            yield {"code": code, "file": relative, "line": call.lineno, "function": function,
                                   "expression": ast.unparse(value), "predicate": None}
                continue
            if not isinstance(call, ast.Call):
                continue
            emitter = getattr(call.func, "id", None) or getattr(call.func, "attr", None)
            emitter = aliases.get(emitter, emitter)
            offset = _EMITTERS.get(emitter)
            if offset is None:
                continue
            name = _enclosing_function(functions, call.lineno)
            keywords = {keyword.arg: keyword.value for keyword in call.keywords}
            value = call.args[offset] if len(call.args) > offset else keywords.get("code")
            codes = _literal_codes(value)
            if not codes and relative == "t2ag_next/core/model.py" and name == "require" and emitter == "DomainError":
                continue  # The core forwards codes already inspected at require call sites.
            for code in codes or (None,):
                condition = (call.args[0] if call.args else keywords.get("condition")) if emitter == "require" else None
                yield {"code": code, "file": relative, "line": call.lineno, "function": name,
                       "expression": ast.unparse(value) if value else "<unresolved arguments>",
                       "predicate": ast.unparse(condition) if condition else None}


def _enclosing_function(functions, line):
    function = max((node for node in functions if node.lineno <= line <= node.end_lineno),
                   key=lambda node: node.lineno, default=None)
    return function.name if function else "<module>"


def function_fingerprints(package_root, symbols):
    """Normalize function ASTs. A changed hash calls for review, not a classroom gate."""
    root = Path(package_root).resolve()
    result = {}
    for relative, names in symbols.items():
        tree = ast.parse((root.parent / relative).read_bytes(), filename=relative)
        functions = {node.name: node for node in ast.walk(tree)
                     if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for name in names:
            node = functions[name]
            basis = ast.dump(node, include_attributes=False).encode()
            result[f"{relative}::{name}"] = hashlib.sha256(basis).hexdigest()
    return result


def _anchor_exists(source_root, path):
    relative, mark, anchor = path.partition("#")
    target = source_root / relative
    if not mark or not target.is_file() or not target.resolve().is_relative_to(source_root):
        return False
    return f'<a id="{anchor}"></a>' in target.read_text(encoding="utf-8")


def audit_runtime_contract(source_root, *, include_orphans=True, gate_evidence=None):
    """Check code/asset/anchor/test references using actual source artifacts."""
    root = Path(source_root).resolve()
    package = root / "t2ag_next"
    resources = package / "resources"
    dispositions = parse_json((resources / "error_dispositions.json").read_bytes())
    clauses = parse_json((resources / "clauses.json").read_bytes())
    errors = []
    if dispositions.get("schema_version") != 1 or clauses.get("schema_version") != 1:
        errors.append("schema_version")
    sites = tuple(error_sites(package))
    emitted = {row["code"] for row in sites if row["code"] is not None}
    codes = dispositions["codes"]
    errors.extend(f"unresolved code: {row['file']}:{row['line']}" for row in sites if row["code"] is None)
    errors.extend(f"unregistered code: {code}" for code in sorted(emitted - codes.keys()))
    if include_orphans:
        errors.extend(f"orphan code: {code}" for code in sorted(codes.keys() - emitted))
    skills = {}
    for path in sorted((root / "docs" / "skills").rglob("*.md")):
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        if not lines or lines[0] != "---":
            continue
        metadata = json.loads(lines[1])
        skills[metadata["id"]] = {step["id"] for step in metadata["steps"]}
    gates = clauses["gates"]
    rule_rows = clauses["clauses"]
    for identity, row in [*gates.items(), *rule_rows.items()]:
        if not _anchor_exists(root, row["anchor"]):
            errors.append(f"invalid anchor: {identity}")
        if any(gate not in gates for gate in row.get("gates", ())):
            errors.append(f"unregistered gate: {identity}")
        if any(skill not in skills for skill in row.get("skills", ())):
            errors.append(f"unregistered skill: {identity}")
    for code, row in codes.items():
        if (row.get("kind") not in KINDS or row.get("actor") not in ACTORS or row.get("basis") not in BASES
                or row.get("retry") not in RETRIES or not isinstance(row.get("message"), str) or not row["message"]):
            errors.append(f"invalid disposition: {code}")
        nav = row.get("navigation")
        if nav is not None and (
            not isinstance(nav, dict) or not {"schema_version", "gate", "clause", "skill", "constraints"} <= nav.keys()
            or nav["schema_version"] != 1 or (nav["gate"] is not None and nav["gate"] not in gates)
            or (nav["clause"] is not None and nav["clause"] not in rule_rows)
            or (nav["skill"] is not None and nav["skill"] not in skills) or nav["constraints"] != []
            or ("step" in nav and nav["step"] not in skills.get(nav["skill"], ()))
        ):
            errors.append(f"invalid navigation: {code}")
        elif nav is not None and nav["clause"] is not None:
            rule = rule_rows[nav["clause"]]
            if ((nav["gate"] is not None and nav["gate"] not in rule["gates"])
                    or (nav["skill"] is not None and nav["skill"] not in rule["skills"])):
                errors.append(f"navigation contradicts clause: {code}")
    fingerprints = {}
    if gate_evidence is not None:
        for gate, evidence in gate_evidence.items():
            if gate not in gates:
                errors.append(f"unregistered gate evidence: {gate}")
            for filename, functions in evidence["functions"].items():
                try:
                    fingerprints.update(function_fingerprints(package, {filename: functions}))
                except (OSError, KeyError, SyntaxError):
                    errors.append(f"missing implementation: {gate} {filename}")
            for filename, name in evidence["tests"]:
                try:
                    tree = ast.parse((root / filename).read_bytes())
                    if not any(isinstance(node, ast.FunctionDef) and node.name == name for node in ast.walk(tree)):
                        errors.append(f"missing test: {gate} {filename}::{name}")
                except (OSError, SyntaxError):
                    errors.append(f"missing test: {gate} {filename}")
        errors.extend(f"gate without evidence: {gate}" for gate in sorted(gates.keys() - gate_evidence.keys()))
    return {"ok": not errors, "errors": errors, "sites": len(sites), "codes": len(emitted),
            "function_fingerprints": fingerprints}
