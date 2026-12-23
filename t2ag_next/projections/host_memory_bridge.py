"""A bounded, reproducible reader for the learner's main-chain evidence."""
from html import escape
import os
import re
import tempfile

from t2ag_next.core.journal import Journal
from t2ag_next.core.localization import resolve_language
from t2ag_next.core.model import get
from t2ag_next.domains.course import episode_evidence
from t2ag_next.projections.lesson_log import _safe_target


PROFILE_MAX_BYTES = 2500


def _line(value):
    return " ".join(value.split()) if isinstance(value, str) else ""


def _excerpt(value, limit):
    text = escape(_line(value), quote=False)
    text = re.sub(r"([\\`*_\[\]~])", r"\\\1", text)
    if len(text.encode("utf-8")) > limit:
        return text.encode("utf-8")[:limit - 3].decode("utf-8", errors="ignore").rstrip("\\") + "…"
    return text


def _recent(state, kinds):
    return sorted((row for row in state["objects"].values() if row["kind"] in kinds),
                  key=lambda row: (-row["version"], row["kind"], row["id"]))


def _plain_markdown_excerpt(body):
    """Strip legacy Markdown heading/list/emphasis syntax for a clean single-line excerpt."""
    body = re.sub(r"\A---\r?\n.*?\r?\n---(?:\r?\n|\Z)", "", body, flags=re.S)
    parts = []
    for raw in body.splitlines():
        cleaned = raw.strip()
        if not cleaned or re.fullmatch(r"[-*_]{3,}", cleaned):
            continue
        cleaned = re.sub(r"^#{1,6}\s*", "", cleaned)
        cleaned = re.sub(r"^[-*+]\s+", "", cleaned)
        cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
        cleaned = re.sub(r"__([^_]+)__", r"\1", cleaned)
        cleaned = cleaned.strip()
        if cleaned:
            parts.append(cleaned)
    return " · ".join(parts)


def _preferences(state, label):
    student = get(state, "student", "current", False) or {}
    items = []
    if mode := _line(student.get("teaching_mode")):
        items.append(label("授课模式", "Teaching mode") + " · " + _excerpt(mode, 105))
    if style := _line(student.get("explanation_style")):
        items.append(label("解释偏好", "Explanation style") + " · " + _excerpt(style, 130))
    # student.update already accepts open declarations. A short scene map remains
    # optional, alongside the free-form preference text used by older instances.
    scenes = student.get("scene_preferences")
    if isinstance(scenes, dict):
        for scene, preference in sorted(scenes.items()):
            if _line(scene) and _line(preference):
                items.append(_excerpt(scene, 48) + " · " + _excerpt(preference, 140))
    for field, title in (("agent_parallel_startup", label("协作并行启动", "Parallel agent startup")),
                         ("agent_background_reporting", label("协作进度汇报", "Agent progress reporting"))):
        value = student.get(field)
        if isinstance(value, (bool, str)) and _line(str(value)):
            items.append(title + " · " + _excerpt(str(value), 120))
    body = student.get("preferences_body")
    if not isinstance(body, str):
        body = student.get("preferences")
    if isinstance(body, str):
        plain = _plain_markdown_excerpt(body)
        if _line(plain):
            items.append(label("已保存偏好摘录", "Saved preference excerpt") + " · " + _excerpt(plain, 190))
    return items


def _domain(state, data):
    """Resolve course or reading attribution from the record's actual anchor."""
    anchor = data.get("anchor") or {}
    kind, identity = anchor.get("anchor_kind"), anchor.get("anchor_id")
    course = data.get("course_id") or (identity if kind == "course" else None)
    reading = data.get("reading_id") or (identity if kind == "reading" else None)
    activity = data.get("activity_id") or (identity if kind == "activity" else None)
    if activity and not course:
        course = (get(state, "activity", activity, False) or {}).get("course_id")
    if course and get(state, "course", course, False) is not None:
        return "course", course
    if reading and get(state, "reading", reading, False) is not None:
        return "reading", reading
    return None


def _original_questions(state):
    for row in _recent(state, {"question", "thought", "dialogue"}):
        kind, identity, data = row["kind"], row["id"], row["data"]
        domain = _domain(state, data)
        if kind == "question" and data.get("student", {}).get("role") == "student":
            yield domain, data["text"], f"question/{identity}", ()
        elif kind == "thought" and data.get("provenance", {}).get("role") == "student":
            if _line(data.get("body")).endswith(("?", "？")):
                yield domain, data["body"], f"thought/{identity}", data.get("tags", ())
        elif kind == "dialogue":
            for entry in reversed(data["entries"]):
                if entry.get("actor", {}).get("role") == "student" and _line(entry["body"]).endswith(("?", "？")):
                    yield domain, entry["body"], f"dialogue/{identity}/{entry['entry_id']}", ()


def _themes(state, label):
    # Reuse explicit learner tags or matching question wording across known
    # scopes. An unanchored dialogue by itself does not establish a domain.
    samples = {}
    for domain, text, reference, tags in _original_questions(state):
        wording = _line(text).rstrip("?？").casefold()
        if domain is None or not wording:
            continue
        for theme, title in [(("question", wording), text), *((("tag", tag), tag) for tag in tags)]:
            scopes = samples.setdefault(theme, {})
            scopes.setdefault(domain, (title, reference))
    for scopes in samples.values():
        if len(scopes) >= 2:
            ((title, first), (_, second)) = list(scopes.values())[:2]
            yield f"{_excerpt(title, 132)} · {label('见', 'see')} {_excerpt(first, 50)} / {_excerpt(second, 50)}"


def _episodes(state):
    for row in _recent(state, {"attempt", "block"} | episode_evidence.DOMAIN_EPISODES):
        kind, identity, data = row["kind"], row["id"], row["data"]
        episode = {"kind": kind, "id": identity}
        if kind == "block":
            for judgment in reversed(data.get("judgments", ())):
                if judgment.get("response_id"):
                    yield {**episode, "response_id": judgment["response_id"]}
        elif kind == "attempt":
            for answer in reversed(data.get("answers", ())):
                if answer.get("problem_id"):
                    yield {**episode, "problem_id": answer["problem_id"]}
        elif data.get("assessment"):
            yield episode


def _episode_label(episode):
    identity = episode_evidence.episode_key(episode)
    return _excerpt("/".join(part for part in identity if part is not None), 78)


def _vector(state, episode):
    report = episode_evidence.read_episode(state, episode)
    if (report["assessment"] or {}).get("effective"):
        vector = report["effective_vector"]
        if vector["reliability"]["interference"] != "affected":
            return vector
    return None


def _blind_spot(state, label):
    abilities = {"explain_basis": label("解释依据", "explain the basis"),
                 "explain_key_step": label("解释关键步骤", "explain the key step"),
                 "identify_error": label("定位错误", "identify the error")}
    for episode in _episodes(state):
        if vector := _vector(state, episode):
            for ability, title in abilities.items():
                claim = vector["understanding"].get(ability, {})
                if claim.get("status") == "failed" and claim.get("evidence_refs"):
                    return f"{label('该次未能', 'Observed difficulty')} · {title} ({_episode_label(episode)})"
    return label("盲区未知", "Blind spots unknown")


def _scaffold(state, label):
    seen = set()
    for row in _recent(state, {"method_feedback"}):
        feedback = row["data"]
        use_id = feedback.get("method_use_id")
        if not use_id or use_id in seen:
            continue
        seen.add(use_id)
        if feedback.get("outcome") != "supported" or not feedback.get("episode_refs"):
            continue
        use = get(state, "method_use", use_id, False) or {}
        if not (use.get("method_kind") and use.get("method_id")):
            continue
        method = get(state, use["method_kind"], use["method_id"], False)
        if method is None or not _line(feedback.get("observation")):
            continue
        for episode in feedback["episode_refs"]:
            vector = _vector(state, episode)
            if vector and vector["result"]["verdict"] == "correct":
                name = _excerpt(method.get("title") or method.get("body") or use_id, 80)
                observation = _excerpt(feedback["observation"], 105)
                return f"{label('获实证支持的脚手架', 'Scaffold supported by evidence')} · {name} · {observation} ({_episode_label(episode)})"
    return label("有效脚手架未知", "Effective scaffolds unknown")


def _frontier(state, label):
    for row in _recent(state, {"question"}):
        question = row["data"]
        if question.get("status") not in {"open", "answered"} or question.get("student", {}).get("role") != "student":
            continue
        domain = _domain(state, question)
        if domain is None or domain[0] != "course":
            continue
        course = get(state, *domain, False) or {}
        if course.get("status") == "ongoing" and _line(question.get("text")):
            text = _excerpt(question["text"], 172)
            reference = _excerpt("question/" + row["id"], 66)
            yield f"{text} · {label('待学生关闭', 'Awaiting learner closure')} ({reference})"


def render_host_profile(state):
    """Project four dimensions, limiting each to preserve space for the others."""
    language = resolve_language(state)["language"]

    def label(zh, en):
        return zh if language == "zh" else en

    title = label("# 四维个人认知镜", "# Learner profile")
    notice = label("由主链单向生成的可再生只读镜像，手改不反写账本。",
                   "Regenerable read-only mirror of the main journal. Editing this page never writes back to the journal.")
    sections = [
        (label("分场景偏好", "Preferences by context"), _preferences(state, label)),
        (label("跨领域原创提问母题", "Recurring original questions across domains"), _themes(state, label)),
        (label("向量实证盲区与有效脚手架", "Vector evidence on blind spots and scaffolds"),
         (_blind_spot(state, label), _scaffold(state, label))),
        (label("活跃认知前沿", "Active lines of inquiry"), _frontier(state, label)),
    ]
    output = [title, "", notice]
    overhead = "\n".join(output) + "\n" + "".join(f"\n## {heading}\n\n" for heading, _ in sections)
    section_bytes = (PROFILE_MAX_BYTES - len(overhead.encode("utf-8"))) // len(sections)
    for heading, items in sections:
        output.extend(("", "## " + heading, ""))
        remaining = section_bytes
        for item in items:
            line = "- " + item
            size = len(line.encode("utf-8")) + 1
            if size <= remaining:
                output.append(line)
                remaining -= size
        if remaining == section_bytes:
            output.append("- " + label("未知", "Unknown"))
    return "\n".join(output) + "\n"


def write_host_profile(instance, state=None):
    """Overwrite the generated page atomically using only the main snapshot."""
    store = Journal(instance)
    target = store.root / "memory" / "host-profile.md"
    _safe_target(target)
    if state is None:
        state = store.read_state()
    content = render_host_profile(state).encode("utf-8")
    updated = not target.exists() or target.read_bytes() != content
    if updated:
        target.parent.mkdir(parents=True, exist_ok=True)
        _safe_target(target)
        fd, temporary = tempfile.mkstemp(prefix=".host-profile-", dir=target.parent)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            _safe_target(target)
            os.replace(temporary, target)
            store._directory_sync(target.parent)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    return {"ok": True, "path": str(target), "updated": updated, "bytes": len(content), "saved_facts_changed": False}


def _host_integration_snippets(language):
    """Return zero-private-term read-only host bridge instructions."""
    if language == "zh":
        return {
            "codex": {
                "host": "Codex",
                "config_file": "AGENTS.md",
                "snippet": (
                    "独立阅读只用 `read reading-resume` 获取本书偏好，跳过共享画像。其他已授权 T2AG 任务中，若 `<instance>/memory/host-profile.md` 存在，"
                    "可将其作为跨宿主共享只读速览（<= 2,500 B）读取；不要把对该页的修改当作账本事实，"
                    "所有正式学习与规则写入仍须经具名 `t2ag_next` CLI 动作（如 `student.update`、`act`）落账。"
                ),
            },
            "claude_code": {
                "host": "Claude Code",
                "config_file": "CLAUDE.md",
                "snippet": (
                    "独立阅读只用 `read reading-resume` 获取本书偏好，跳过共享画像。其他已授权 T2AG 任务中，若 `<instance>/memory/host-profile.md` 存在，"
                    "可将其作为跨宿主共享只读速览（<= 2,500 B）读取；宿主自身 memory 仅记任务协作事项，"
                    "所有正式学习与偏好写入仍须经具名 `t2ag_next` CLI 动作落账。"
                ),
            },
            "antigravity": {
                "host": "Antigravity",
                "config_file": "AGENTS.md",
                "snippet": (
                    "独立阅读只用 `read reading-resume` 获取本书偏好，跳过共享画像。其他已授权 T2AG 任务中，若 `<instance>/memory/host-profile.md` 存在，"
                    "可将其作为跨宿主共享只读速览（<= 2,500 B）读取；仅通过 `notebook` 刷新该镜像，"
                    "所有正式学习与规则写入仍须经具名 `t2ag_next` CLI 动作落账。"
                ),
            },
        }
    return {
        "codex": {
            "host": "Codex",
            "config_file": "AGENTS.md",
            "snippet": (
                "For standalone reading, skip the shared profile and use `read reading-resume`. For other authorized T2AG work, read `<instance>/memory/host-profile.md` (if present) "
                "as a shared read-only overview (<= 2,500 B); never treat edits to that mirror as ledger facts, "
                "and commit all formal learning or rule updates only via named `t2ag_next` CLI actions "
                "(such as `student.update` or `act`)."
            ),
        },
        "claude_code": {
            "host": "Claude Code",
            "config_file": "CLAUDE.md",
            "snippet": (
                "For standalone reading, skip the shared profile and use `read reading-resume`. For other authorized T2AG work, read `<instance>/memory/host-profile.md` (if present) "
                "as a shared read-only overview (<= 2,500 B); keep host memory for task notes only, "
                "and commit all formal learning or preference updates via named `t2ag_next` CLI actions."
            ),
        },
        "antigravity": {
            "host": "Antigravity",
            "config_file": "AGENTS.md",
            "snippet": (
                "For standalone reading, skip the shared profile and use `read reading-resume`. For other authorized T2AG work, read `<instance>/memory/host-profile.md` (if present) "
                "as a shared read-only overview (<= 2,500 B); refresh that mirror only with `notebook`, "
                "and commit all formal learning or rule updates exclusively through named `t2ag_next` CLI actions."
            ),
        },
    }


def host_bridge_status(instance, state=None):
    """Read-only check of `<instance>/memory/host-profile.md` and host setup snippets."""
    store = Journal(instance)
    target = store.root / "memory" / "host-profile.md"
    _safe_target(target)
    if state is None:
        state = store.read_state()
    language = resolve_language(state)["language"]
    expected = render_host_profile(state).encode("utf-8")
    exists = target.is_file()
    actual = target.read_bytes() if exists else b""
    actual_size = len(actual)
    within_budget = actual_size <= PROFILE_MAX_BYTES
    aligned = exists and actual == expected
    if not exists:
        status = "missing"
    elif not within_budget:
        status = "oversize"
    elif not aligned:
        status = "stale"
    else:
        status = "current"
    return {
        "ok": True,
        "read_only": True,
        "saved_facts_changed": False,
        "host_directories_touched": False,
        "language": language,
        "path": str(target),
        "relative_path": "memory/host-profile.md",
        "exists": exists,
        "bytes": actual_size,
        "max_bytes": PROFILE_MAX_BYTES,
        "within_budget": within_budget,
        "revision": state["revision"],
        "expected_bytes": len(expected),
        "aligned": aligned,
        "fresh": aligned,
        "status": status,
        "host_snippets": _host_integration_snippets(language),
    }
