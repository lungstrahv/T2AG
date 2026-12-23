"""Read-only quotation delivery from a separately fixed, authorized manifest.

The controlled HTML is a visible reading copy, not a delivery claim. Verification
reopens that copy and checks both its complete bytes and every manifest slot.
No text from a failed or incomplete check is returned to callers.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import html
import json
import os
from pathlib import Path
import re
import stat

from t2ag_next.core.journal import Journal
from t2ag_next.core.model import DomainError, get, parse_json, require, version

_FORMAT = "t2ag.quotation.v1"
_HEAD = ('<!doctype html>\n<html lang="zh"><meta charset="utf-8">\n'
         '<title>引文核对稿</title>\n'
         '<style>body{max-width:54em;margin:2em auto;padding:0 1em;font-family:sans-serif}'
         'blockquote{white-space:pre-wrap;overflow-wrap:anywhere}small{overflow-wrap:anywhere}</style>\n'
         '<body><h1>原文引文</h1>\n')
_TAIL = '</body></html>\n'
_SECTION = re.compile(r'<section data-key="([^"]*)" data-meta="([^"]*)">\n'
                      r'<h2>(.*?)</h2>\n<p>(.*?)</p>\n'
                      r'<blockquote>(.*?)</blockquote>\n</section>\n', re.S)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sha(value):
    return hashlib.sha256(value if isinstance(value, bytes) else value.encode("utf-8")).hexdigest()


def _name(value):
    return isinstance(value, str) and bool(value.strip())


def validate_manifest(manifest):
    require(isinstance(manifest, dict) and set(manifest) <=
            {"authorized", "instance_id", "course_id", "activity_id", "dialogue_id", "items"},
            "QUOTATION_MANIFEST", "Use only the manifest fields.")
    require(manifest.get("authorized") is True, "QUOTATION_AUTHORIZATION", "Explicit authorization is required.")
    require(_name(manifest.get("instance_id")), "QUOTATION_INSTANCE", "The fixed manifest must name its authorized instance.")
    if "dialogue_id" in manifest:
        require(not {"course_id", "activity_id"}.intersection(manifest) and _name(manifest["dialogue_id"]),
                "QUOTATION_SCOPE", "Use one formal dialogue or a course scope.")
        scope = {"dialogue_id": manifest["dialogue_id"]}
    else:
        require(_name(manifest.get("course_id")) and
                ("activity_id" not in manifest or _name(manifest["activity_id"])),
                "QUOTATION_SCOPE", "A course scope is required.")
        scope = {name: manifest[name] for name in ("course_id", "activity_id") if name in manifest}
    items = manifest.get("items")
    require(isinstance(items, list) and bool(items), "QUOTATION_ITEMS", "A nonempty, fixed item list is required.")
    seen = set()
    for item in items:
        require(isinstance(item, dict) and set(item) <= {"key", "original", "record"}
                and _name(item.get("key")) and isinstance(item.get("original"), dict),
                "QUOTATION_ITEM", "Each slot needs a key and an original pointer.")
        require(item["key"] not in seen, "QUOTATION_DUPLICATE", "Slot keys must be unique.")
        seen.add(item["key"])
        if "record" in item:
            record = item["record"]
            require(isinstance(record, dict) and set(record) == {"kind", "id", "version"}
                    and record["kind"] == "thought" and _name(record["id"])
                    and type(record["version"]) is int and record["version"] > 0,
                    "QUOTATION_RECORD", "A record pointer must name an exact thought version.")
    return scope


def _record(state, scope, pointer, text, binding, first_difference):
    from t2ag_next.domains.originals import resolve

    data = get(state, pointer["kind"], pointer["id"])
    require(version(state, pointer["kind"], pointer["id"]) == pointer["version"],
            "QUOTATION_RECORD_VERSION", "The record pointer is not current.")
    require(all(data.get(k) == v for k, v in scope.items()),
            "QUOTATION_RECORD_SCOPE", "The record is outside the fixed scope.")
    if "dialogue_id" in scope:
        require(not data.get("course_id") and not data.get("activity_id"),
                "QUOTATION_RECORD_SCOPE", "Use the same neutral formal dialogue.")
    provenance = data.get("provenance", {})
    body = data.get("body")
    bound = data.get("original")
    if bound is None:
        if data.get("activity_id") and binding is not None:
            source = get(state, binding["kind"], binding["id"])
            require(data["activity_id"] == source.get("activity_id"),
                    "QUOTATION_RECORD_SCOPE", "The legacy note and task source belong to different activities.")
        difference = first_difference(text, body) if isinstance(text, str) and isinstance(body, str) else None
        return {"status": "legacy_mismatch" if difference is not None else "legacy_unbound", "ok": False,
                "literal_match": difference is None if text is not None else None,
                **({"first_difference": difference} if difference is not None else {}),
                "review_needed": True, "historical_binding_confirmed": False}, False

    # Judge the retained record against its OWN binding. A task selecting another
    # valid source (or a shorter range) cannot invalidate a correct old record.
    problems, own_text, own_binding = [], None, None
    try:
        own_text, own_binding = resolve(state, scope, bound)
        if data.get("activity_id"):
            source = get(state, own_binding["kind"], own_binding["id"])
            require(data["activity_id"] == source.get("activity_id"),
                    "QUOTATION_RECORD_SCOPE", "The record and its own source belong to different activities.")
        if bound != own_binding:
            problems.append("QUOTATION_RECORD_BINDING")
    except DomainError as exc:
        problems.append(exc.code)
    own_difference = first_difference(own_text, body) if isinstance(own_text, str) and isinstance(body, str) else None
    if own_text is not None and (not isinstance(body, str) or own_difference is not None):
        problems.append("QUOTATION_RECORD_TEXT")
    if not (isinstance(provenance, dict) and provenance.get("role") == "student"
            and isinstance(bound, dict) and bound.get("role") == "student"
            and provenance.get("text") == body and _name(provenance.get("source"))):
        problems.append("QUOTATION_RECORD_ATTRIBUTION")
    same_binding = binding == bound if binding is not None else None
    manifest_difference = first_difference(text, body) if isinstance(text, str) and isinstance(body, str) else None
    status = "record_mismatch" if problems else ("verified" if same_binding else "manifest_binding_mismatch")
    return {"status": status, "ok": status == "verified", "problems": problems,
            "record_original_verified": not problems, "manifest_binding_matches": same_binding,
            "literal_match": manifest_difference is None if text is not None else None,
            **({"first_difference": manifest_difference} if manifest_difference is not None else {}),
            **({"record_first_difference": own_difference} if own_difference is not None else {}),
            "historical_binding_confirmed": not problems}, bool(problems)


def _attribution(binding):
    role = {"student": "学生", "teacher": "教师"}.get(binding.get("role"), "署名待核")
    kind = {"question": "问题", "attempt": "作答", "block": "课堂回应", "dialogue": "正式对话"}.get(binding["kind"], "原件")
    parts = [role, f'{kind}：{binding["id"]}（第 {binding["version"]} 版）']
    for field, label in (("entry_id", "发言"), ("problem_id", "题号"), ("response_id", "回应")):
        if field in binding:
            parts.append(f'{label}：{binding[field]}')
    if "answer_index" in binding:
        parts.append(f'第 {binding["answer_index"] + 1} 条答复')
    parts.append(f'原文第 {binding["start"] + 1}—{binding["end"]} 个字符，共 {binding["end"] - binding["start"]} 字符（含标点和空白）')
    return " · ".join(parts)


def _scope_label(scope):
    if "dialogue_id" in scope:
        return "正式对话：" + scope["dialogue_id"]
    return "课程：" + scope["course_id"] + (" · 活动：" + scope["activity_id"] if "activity_id" in scope else "")


def _render(payload):
    rendered = _HEAD + '<p data-context="' + html.escape(_json(payload["context"]), quote=True) + '">'
    rendered += html.escape(_scope_label(payload["context"]["scope"])) + '</p>\n'
    for item in payload["items"]:
        metadata = {k: v for k, v in item.items() if k != "text"}
        rendered += ('<section data-key="' + html.escape(item["key"], quote=True)
                     + '" data-meta="' + html.escape(_json(metadata), quote=True) + '">\n<h2>'
                     + html.escape(item["key"]) + '</h2>\n<p>'
                     + html.escape(_attribution(item["binding"])) + '</p>\n<blockquote>'
                     + html.escape(item["text"]) + '</blockquote>\n</section>\n')
    return (rendered + _TAIL).encode("utf-8")


def _parse(raw):
    document = raw.decode("utf-8")
    require(document.startswith(_HEAD) and document.endswith(_TAIL),
            "QUOTATION_FILE_FORMAT", "The controlled document template changed.")
    body = document[len(_HEAD):-len(_TAIL)]
    header = re.match(r'<p data-context="([^"]*)">(.*?)</p>\n', body, re.S)
    require(header is not None, "QUOTATION_FILE_FORMAT", "The document context is absent or malformed.")
    context = parse_json(html.unescape(header[1]))
    require(isinstance(context, dict) and set(context) == {"format", "instance_id", "scope", "manifest_sha256"}
            and isinstance(context["scope"], dict), "QUOTATION_FILE_FORMAT", "Malformed draft context.")
    items, offset = [], header.end()
    while offset < len(body):
        section = _SECTION.match(body, offset)
        require(section is not None, "QUOTATION_FILE_FORMAT", "A section is malformed or unexpected content is present.")
        metadata = parse_json(html.unescape(section[2]))
        require(isinstance(metadata, dict) and set(metadata) in ({"key", "binding"}, {"key", "binding", "record"})
                and isinstance(metadata.get("binding"), dict) and metadata.get("key") == html.unescape(section[1]),
                "QUOTATION_FILE_FORMAT", "Section identity metadata is inconsistent.")
        items.append({**metadata, "text": html.unescape(section[5])})
        offset = section.end()
    payload = {"context": context, "items": items}
    require(_render(payload) == raw, "QUOTATION_FILE_TEMPLATE", "Visible labels, escaping or the template changed.")
    return payload


def _path(instance, value, *, writing):
    require(isinstance(value, (str, os.PathLike)), "QUOTATION_PATH", "A local regular-file path is required.")
    requested = Path(value)
    require(not str(requested).startswith(("\\\\", "//")) and ".." not in requested.parts
            and ":" not in str(requested)[len(requested.drive):]
            and (not requested.drive or requested.is_absolute()),
            "QUOTATION_PATH", "Use an unambiguous local file path.")
    target = requested.absolute()
    require(target.suffix.lower() in {".html", ".htm"}, "QUOTATION_PATH", "Controlled quotation drafts must use .html or .htm.")
    reserved = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {f"{prefix}{n}" for prefix in ("COM", "LPT") for n in "123456789¹²³"}
    require(all(part == target.anchor or part not in ("", ".", "..") and part == part.rstrip(" .")
                and part.split(".")[0].upper() not in reserved for part in target.parts),
            "QUOTATION_PATH", "Device names and ambiguous Windows path components are not quotation files.")
    for ancestor in (target, *target.parents):
        if ancestor.exists() or ancestor.is_symlink():
            info = ancestor.lstat()
            require(not stat.S_ISLNK(info.st_mode) and not (getattr(info, "st_file_attributes", 0) & 0x400),
                    "QUOTATION_PATH", "Quotation files cannot traverse links or reparse points.")
    root = Path(instance).resolve()
    require(target != root and root not in target.parents,
            "QUOTATION_INSTANCE_PATH", "Quotation delivery cannot read or write inside the instance.")
    if writing:
        require(not target.exists() and target.parent.is_dir(), "QUOTATION_OUTPUT_EXISTS", "Use a new file in an existing directory.")
    else:
        require(target.is_file(), "QUOTATION_PATH", "The controlled draft must be an existing regular file.")
    return target


def _verify(raw, expected, first_difference):
    results, errors = [], []
    try:
        actual = _parse(raw)
    except (DomainError, UnicodeError, ValueError, KeyError, TypeError):
        canonical = _render(expected)
        return [], [{"code": "QUOTATION_FILE_FORMAT", "message": "The controlled draft cannot be parsed or its template changed.",
                     "first_difference": next((i for i, (a, b) in enumerate(zip(canonical, raw)) if a != b), min(len(canonical), len(raw))),
                     "offset_unit": "byte"}]
    if actual["context"] != expected["context"]:
        errors.append({"code": "QUOTATION_CONTEXT", "message": "The scope or fixed manifest identity differs."})
    seen = set()
    by_key = {}
    for item in actual["items"]:
        key = item.get("key")
        if not isinstance(key, str) or key in seen:
            errors.append({"code": "QUOTATION_FILE_DUPLICATE", "message": "The draft has an ambiguous slot."})
        else:
            seen.add(key)
            by_key[key] = item
    for wanted in expected["items"]:
        key = wanted["key"]
        found = by_key.pop(key, None)
        row = {"key": key, "status": "verified"}
        if found is None:
            row.update(status="missing", first_difference=0)
        else:
            diff = first_difference(wanted["text"], found["text"])
            if diff is not None:
                row.update(status="text_mismatch", first_difference=diff)
            if {k: v for k, v in wanted.items() if k != "text"} != {k: v for k, v in found.items() if k != "text"}:
                row.update(status="identity_mismatch")
        results.append(row)
    if by_key:
        errors.append({"code": "QUOTATION_EXTRA_ITEMS", "message": "The draft contains slots outside the fixed manifest."})
    # Exact bytes also protect order, visible attribution and all unexpected edits.
    canonical = _render(expected)
    if raw != canonical:
        errors.append({"code": "QUOTATION_FILE_DIFFERENCE", "message": "The actual draft differs from the complete expected document.",
                       "first_difference": next((i for i, (a, b) in enumerate(zip(canonical, raw)) if a != b), min(len(canonical), len(raw))),
                       "offset_unit": "byte"})
    return results, errors


def run(instance, manifest, *, output=None, verify=None):
    """Extract, create a new visible draft, or verify a controlled actual draft.

    Errors contain structural diagnostics only. Neither a draft nor a partial
    extraction receives a passing claim when any slot lacks verification.
    """
    result = {"ok": False, "read_only": True, "mode": "verify" if verify is not None else ("output" if output is not None else "extract"),
              "items": [], "errors": []}
    try:
        require(output is None or verify is None, "QUOTATION_MODE", "Choose output or verify, not both.")
        manifest = deepcopy(manifest)
        scope = validate_manifest(manifest)
        from t2ag_next.domains.originals import resolve, first_difference
        store = Journal(instance)
        state = store.read_state()
        identity = store.last_verification["instance_id"]
        require(identity == manifest["instance_id"], "QUOTATION_INSTANCE", "The fixed manifest belongs to another instance.")
        result.update(instance_id=identity, scope=scope, revision=state["revision"], manifest_sha256=_sha(_json(manifest)))
        target, raw = None, None
        if output is not None or verify is not None:
            target = _path(instance, output if output is not None else verify, writing=output is not None)
        if verify is not None:
            raw = target.read_bytes()
            result.update(output=str(target), output_sha256=_sha(raw))
        resolved, changed, potential = [], [], []
        for item in manifest["items"]:
            row = {"key": item["key"], "status": "verified"}
            text, binding = None, None
            try:
                text, binding = resolve(state, scope, item["original"])
                row["binding"] = deepcopy(binding)
                resolved.append({"key": item["key"], "binding": binding, "text": text,
                                 **({"record": item["record"]} if "record" in item else {})})
            except DomainError as exc:
                row.update(status="unverified", code=exc.code)
            if "record" in item:
                try:
                    check, wrong = _record(state, scope, item["record"], text, binding, first_difference)
                    row.update(record=deepcopy(item["record"]), record_check=check)
                    if not check["ok"]:
                        row["status"] = check["status"]
                    if wrong:
                        changed.append((item["record"]["kind"], item["record"]["id"]))
                    elif check["status"] == "legacy_mismatch":
                        potential.append((item["record"]["kind"], item["record"]["id"]))
                except DomainError as exc:
                    row.update(status="unverified", record_code=exc.code)
            result["items"].append(row)
        if (changed or potential) and "course_id" in scope:
            from t2ag_next.service.r5i import original_impact
            for name, pointers in (("impact", changed), ("potential_impact", potential)):
                if pointers:
                    result[name] = original_impact(state, scope["course_id"], list(dict.fromkeys(pointers)), activity_id=scope.get("activity_id"))
            if potential:
                result["potential_impact_status"] = "Review pointers only: historic record has no binding; no conclusion was invalidated."
        if any(row["status"] != "verified" for row in result["items"]):
            result["errors"].append({"code": "QUOTATION_INCOMPLETE", "message": "At least one original or record is unverified; no quotation text is returned."})
            return result
        payload = {"context": {"format": _FORMAT, "instance_id": identity, "scope": scope, "manifest_sha256": result["manifest_sha256"]}, "items": resolved}
        if output is None and verify is None:
            result.update(ok=True, extracts=resolved)
            return result
        if output is not None:
            with target.open("xb") as stream:
                stream.write(_render(payload))
                stream.flush()
                os.fsync(stream.fileno())
            raw = target.read_bytes()
        checks, errors = _verify(raw, payload, first_difference)
        result.update(output=str(target), output_sha256=_sha(raw), delivery_checks=checks, errors=errors,
                      ok=not errors and all(row["status"] == "verified" for row in checks))
        return result
    except DomainError as exc:
        result["errors"].append({"code": exc.code, "message": "Quotation validation failed; check the fixed manifest, scope, original or local file."})
    except (OSError, ValueError, TypeError, KeyError, UnicodeError):
        result["errors"].append({"code": "QUOTATION_IO_OR_STRUCTURE", "message": "The snapshot or controlled file could not be read, written or structurally validated."})
    return result
