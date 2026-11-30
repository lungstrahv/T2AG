"""Built-in default teacher (T001) and the shared teacher overlay for new instances.

The texts ship as documents under docs/teachers/<zh|en>/ (taken from the public template repository).
Only T001 is built in; other teachers are the student's own and are registered per instance.
A new instance registers them once, right after its genesis record; an instance that already has any
teacher or overlay (for example a migrated one) is never touched.
"""
from __future__ import annotations

import hashlib

from t2ag_next import PACKAGE_ROOT
from t2ag_next.core.model import put

ROOT = PACKAGE_ROOT.parent
TEMPLATE_IDS = ("T001",)
OVERLAY_ID = "current"
DEFAULT_TEACHER_ID = "T001"
REQUEST_ID = "__builtin_teacher_defaults__"


def _language(language):
    return "en" if str(language or "zh").startswith("en") else "zh"


def _document(language, name, resource_root=None):
    relative = f"docs/teachers/{_language(language)}/{name}.md"
    root = ROOT if resource_root is None else resource_root
    text = (root / relative).read_text(encoding="utf-8")
    return relative, text, hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sections(text):
    """Bulleted lines under each '## ' heading of the overlay document."""
    sections, current = {}, None
    for line in text.splitlines():
        if line.startswith("## "):
            current = sections.setdefault(line[3:].strip(), [])
        elif current is not None and line.startswith("- "):
            current.append(line[2:].strip())
    return list(sections.values())


def _split(item):
    for separator in ("：", ": "):
        if separator in item:
            label, value = item.split(separator, 1)
            return label.strip(), value.strip()
    return item, ""


def builtin_effects(state, language, *, resource_root=None):
    """Effects that register the built-in teachers and shared overlay, or [] when any already exist."""
    if any(obj["kind"] in ("teacher", "teacher_overlay") for obj in state["objects"].values()):
        return []
    effects = []
    for identity in TEMPLATE_IDS:
        relative, text, sha = _document(language, identity, resource_root)
        name = next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), identity)
        effects.append(put("teacher", identity, {
            "name": name, "template": text, "overlay": {}, "identity_kind": "template_role",
            "provenance": {"source": "builtin", "file": relative, "sha256": sha}}))
    relative, text, sha = _document(language, "overlay", resource_root)
    overrides, fixed = _sections(text)
    effects.append(put("teacher_overlay", OVERLAY_ID, {
        "scope": "shared", "preferences": {}, "items": dict(_split(item) for item in overrides),
        "non_overridable": fixed, "authority": "presentation_preferences",
        "provenance": {"source": "builtin", "file": relative, "sha256": sha}}))
    return effects


def apply_builtin_defaults(store, language, *, resource_root=None):
    """Record the built-in defaults on a new instance in one transaction; no-op otherwise.

    "New" means only the genesis record exists (revision 0): an older instance without teachers is not
    silently given them by re-running init (DEV11 review F2).
    """
    state = store.read_state()
    if state["revision"] != 0 or not builtin_effects(state, language, resource_root=resource_root):
        return None
    request = {"request_id": REQUEST_ID, "action": REQUEST_ID, "payload": {"language": _language(language)},
               "actor": {"role": "system", "source": "t2ag_next.teachers",
                         "text": "Built-in teacher templates and shared overlay for a new instance; no student agreement is inferred."},
               "expected": {}}
    return store.apply(request, lambda state, _request: builtin_effects(state, language, resource_root=resource_root))


DOMAIN_DECLARATION = {
    "kinds": {"teacher", "teacher_overlay"},
    "checks": {
        "references": {"teacher"},
        "domain_references": {"teacher", "teacher_overlay"},
    },
}
