"""On-demand reading pages for neutral dialogue."""
from html import escape

from t2ag_next.core.journal import Journal
from t2ag_next.core.localization import resolve_language
from t2ag_next.core.model import get
from t2ag_next.domains.common import _all
from t2ag_next.projections.lesson_log import _atomic_write, _component, _managed_text, _safe_target, _split_existing


def _after_class_rows(state, activity_id):
    activity = get(state, "activity", activity_id, False)
    if not activity or activity.get("activity_type") != "lesson":
        return []
    return [(identity, dialogue) for identity, dialogue in _all(state, "dialogue")
            if dialogue["channel"] == "after_class" and dialogue["entries"]
            and dialogue.get("anchor", {}).get("anchor_kind") == "activity"
            and dialogue["anchor"]["anchor_id"] == activity_id]


def after_class_link(language):
    label = "课后对话" if language == "zh" else "After-class dialogue"
    return f"[{label}](after_class.md)\n\n"


def _render_entries(dialogue):
    text = ""
    for entry in dialogue["entries"]:
        role = escape(entry["actor"]["role"])
        text += f"**{role}**\n\n"
        text += "\n".join("> " + line for line in entry["body"].splitlines()) + "\n\n"
    return text


def render_after_class(state, activity_id, *, language):
    rows = _after_class_rows(state, activity_id)
    if not rows:
        return None
    if language == "zh":
        text = "# 课后对话\n\n[讲义](teaching_log.md) · [学习记录](learning_record.md)\n\n"
    else:
        text = "# After-class dialogue\n\n[Lesson reader](teaching_log.md) · [Learning record](learning_record.md)\n\n"
    for identity, dialogue in rows:
        text += "## " + escape(" ".join(identity.split())) + "\n\n" + _render_entries(dialogue)
    return text


def prepare_dialogue_page(target, owner, body):
    """Validate the managed region before publishing any dependent pages."""
    _safe_target(target)
    old = target.read_bytes() if target.exists() else None
    prefix, suffix, managed = _split_existing(old or b"", owner)
    text = _managed_text(owner, body, prefix, suffix if managed else suffix + "\n")[0]
    return text.encode("utf-8"), old


def export_inquiries(instance, *, language=None):
    """Publish one page for each unanchored dialogue on explicit refresh."""
    store = Journal(instance)
    with store._lock():
        state = store._read_locked()[0]
        language = resolve_language(state, language)["language"]
        directory = store.root / "exports" / "_inquiries"
        pages = []
        for identity, dialogue in _all(state, "dialogue"):
            if "anchor" in dialogue or not dialogue["entries"]:
                continue
            target = directory / (_component(identity, identity="dialogue:" + identity) + ".md")
            title = "自由提问" if language == "zh" else "Inquiry"
            body = f"# {title}\n\n" + _render_entries(dialogue)
            content, old = prepare_dialogue_page(target, "inquiry:" + identity, body)
            pages.append({"dialogue_id": identity, "path": str(target),
                          "updated": _atomic_write(store, target, content, old)})
        return {"ok": True, "path": str(directory), "pages": pages, "render_language": language,
                "saved_facts_changed": False}
