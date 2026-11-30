"""Compact classroom teaching floor, continuation orientation and pacing reference for resume."""

from copy import deepcopy
import re

from t2ag_next.core.localization import resolve_language
from t2ag_next.core.model import get


def _entities(state: dict, kind: str) -> dict:
    return {
        row["id"]: row["data"]
        for row in state.get("objects", {}).values()
        if row.get("kind") == kind
    }

_FRONTMATTER_RE = re.compile(r"\A---\r?\n.*?\r?\n---\r?\n", re.S)
_SECTION_HEADING_RE = re.compile(r"^##\s+(.+?)\s*$", re.M)
_NUMBERED_ITEM_RE = re.compile(r"^\s*(\d+)\.\s+(.+?)\s*$")
_BULLET_ITEM_RE = re.compile(r"^\s*[-*]\s+(.+?)\s*$")
_RULE_TAG_ONLY_RE = re.compile(r"<!--\s*rule:\s*(TEACH-ROUTE-\d+)\s*-->")
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->")

_PRIORITY_RULE_NUMBERS = (1, 3, 4, 10)
_PRIORITY_ROUTE_IDS = ("TEACH-ROUTE-005", "TEACH-ROUTE-003", "TEACH-ROUTE-006", "TEACH-ROUTE-004")

_CORE_HEADING_KEYWORDS = (
    "行为准则", "不可违反", "不可覆盖", "核心准则", "底线",
    "behavioural rules", "behavioral rules", "never to be violated", "non-overridable", "not overridable", "core rules",
)
_TABOO_HEADING_KEYWORDS = (
    "禁忌", "表达禁忌", "禁止", "不要", "忌用",
    "taboo", "taboos", "forbid", "forbidden", "prohibit", "avoid",
)
_ZH_TABOO_RE = re.compile(
    r"(严禁|禁止|不得使用|不要用|不要使用|忌用|拒绝使用|不接受|别用|切勿"
    r"|(?:不|禁|忌|拒绝|避免|少用|未解释|未经解释|空泛)[^\n。；;]{0,16}(?:比喻|类比|修辞|黑话|鸡汤|煽情)"
    r"|(?:比喻|类比|黑话)[^\n。；;]{0,12}(?:不|禁|忌|拒绝|避免|未解释|未经解释))"
)
_EN_TABOO_RE = re.compile(
    r"(?i)(\b(?:taboo|taboos|forbid|forbidden|prohibit|prohibited|never\s+use|do\s+not\s+use|don't\s+use|avoid\s+using)\b"
    r"|\b(?:no|avoid|without|never)\b[^\n.;]{0,36}\b(?:metaphors?|analog(?:y|ies)|jargon|fluff)\b"
    r"|\bunexplained\s+metaphors?\b|\bempty\s+analog(?:y|ies)\b)"
)
_DEFAULT_OVERLAY_BOILERPLATE = (
    "沿用模板", "待确认", "默认允许", "默认不自动生成",
    "inherit from the template", "to be confirmed", "allowed by default", "never auto-generated",
)


def _clean_line(text: str, *, max_chars: int = 72) -> str:
    cleaned = _HTML_COMMENT_RE.sub("", text or "")
    cleaned = cleaned.replace("**", "").replace("`", "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    for sep in ("；", "; ", "。", ". ", "，", ", "):
        cut = cleaned.rfind(sep, 16, max_chars)
        if cut > 0:
            return cleaned[:cut].rstrip("；;。.,， ")
    return cleaned[: max_chars - 1].rstrip() + "…"


def _split_sections(markdown_text: str) -> list[tuple[str, str]]:
    stripped = _FRONTMATTER_RE.sub("", markdown_text or "")
    matches = list(_SECTION_HEADING_RE.finditer(stripped))
    if not matches:
        return [("", stripped)]
    sections = []
    if matches[0].start() > 0:
        sections.append(("", stripped[: matches[0].start()]))
    for idx, match in enumerate(matches):
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(stripped)
        sections.append((match.group(1).strip(), stripped[match.end() : end]))
    return sections


def _extract_teacher_core_rules(state: dict, course: dict, *, max_rules: int = 6) -> list[str]:
    teacher = get(state, "teacher", course["teacher_id"], False) if course.get("teacher_id") else None
    template = (teacher or {}).get("template") or ""
    is_cjk = bool(re.search(r"[\u4e00-\u9fff]", template))
    char_cap = 42 if is_cjk else 68

    numbered_core: list[tuple[int, str]] = []
    bullet_core: list[str] = []
    route_rules: dict[str, str] = {}
    fallback_items: list[str] = []

    for heading, section_body in _split_sections(template):
        heading_low = heading.lower()
        in_core = any(kw in heading_low for kw in _CORE_HEADING_KEYWORDS)
        pending_route_ids: list[str] = []
        lines = section_body.splitlines()
        idx = 0
        while idx < len(lines):
            line = lines[idx].strip()
            idx += 1
            if not line or line.startswith((">", "#", "|", "---")):
                continue
            tags = _RULE_TAG_ONLY_RE.findall(line)
            if tags:
                pending_route_ids.extend(tags)
                remainder = _HTML_COMMENT_RE.sub("", line).strip()
                remainder = re.sub(r"^[-*]\s+", "", remainder).strip()
                if not remainder:
                    continue
                line = f"- {remainder}"
            if pending_route_ids:
                body_text = re.sub(r"^[-*]\s+", "", line).strip()
                while idx < len(lines):
                    nxt = lines[idx].strip()
                    if not nxt or nxt.startswith(("-", "*", "#", ">", "|", "---", "<!--")) or _NUMBERED_ITEM_RE.match(nxt):
                        break
                    body_text = f"{body_text} {nxt}"
                    idx += 1
                cleaned_route = _clean_line(body_text, max_chars=char_cap - 14)
                if cleaned_route:
                    for rid in pending_route_ids:
                        route_rules.setdefault(rid, f"{rid}: {cleaned_route}")
                pending_route_ids.clear()
                continue
            num_match = _NUMBERED_ITEM_RE.match(line)
            if num_match:
                num = int(num_match.group(1))
                item_text = _clean_line(num_match.group(2), max_chars=char_cap)
                if in_core:
                    numbered_core.append((num, item_text))
                else:
                    fallback_items.append(item_text)
                continue
            bul_match = _BULLET_ITEM_RE.match(line)
            if bul_match:
                item_text = _clean_line(bul_match.group(1), max_chars=char_cap)
                if in_core:
                    bullet_core.append(item_text)
                else:
                    fallback_items.append(item_text)

    selected: list[str] = []
    seen: set[str] = set()

    def add(item: str) -> None:
        if item and item not in seen and len(selected) < max_rules:
            seen.add(item)
            selected.append(item)

    if numbered_core:
        by_num = {num: text for num, text in numbered_core}
        if len(numbered_core) > 5 and any(n in by_num for n in _PRIORITY_RULE_NUMBERS):
            for n in _PRIORITY_RULE_NUMBERS:
                if n in by_num and len(selected) < max_rules - (2 if route_rules else 0):
                    add(by_num[n])
        for _, text in numbered_core:
            if len(selected) >= max_rules - (2 if route_rules else 0):
                break
            add(text)

    for text in bullet_core:
        if len(selected) >= max_rules - (1 if route_rules else 0):
            break
        add(text)

    for rid in _PRIORITY_ROUTE_IDS:
        if rid in route_rules:
            add(route_rules[rid])
    for rid, text in sorted(route_rules.items()):
        add(text)

    if not selected:
        for text in fallback_items:
            add(text)
        if not selected and template.strip():
            for raw_line in _FRONTMATTER_RE.sub("", template).splitlines():
                line = raw_line.strip()
                if line and not line.startswith(("#", ">", "---")):
                    add(_clean_line(line, max_chars=char_cap))

    for overlay_id in (course.get("teacher_overlay_id"), "current"):
        if len(selected) >= max_rules or not overlay_id:
            break
        overlay = get(state, "teacher_overlay", overlay_id, False)
        if not overlay or (overlay_id == "current" and "course_id" in overlay and course.get("teacher_overlay_id") != "current"):
            continue
        for rule in overlay.get("non_overridable") or []:
            if isinstance(rule, str):
                add(_clean_line(rule, max_chars=char_cap))

    return selected


def _matches_personal_taboo(line: str) -> bool:
    low = line.lower()
    if any(bp in low for bp in _DEFAULT_OVERLAY_BOILERPLATE):
        return False
    return bool(_ZH_TABOO_RE.search(line) or _EN_TABOO_RE.search(line))


def _collect_taboo_strings(value, out: list[str], *, explicit_field: bool = False) -> None:
    if isinstance(value, str):
        for raw in re.split(r"[\r\n]+", _FRONTMATTER_RE.sub("", value)):
            stripped = raw.strip()
            if not stripped or stripped.startswith((">", "---")):
                continue
            stripped = re.sub(r"^\s*(?:\d+\.|[-*])\s+", "", stripped).strip()
            if not stripped or stripped.startswith("#"):
                continue
            if explicit_field or _matches_personal_taboo(stripped):
                out.append(_clean_line(stripped, max_chars=96))
    elif isinstance(value, list):
        for item in value:
            _collect_taboo_strings(item, out, explicit_field=explicit_field)
    elif isinstance(value, dict):
        for k, v in value.items():
            key_low = str(k).lower()
            is_taboo_key = any(t in key_low for t in ("taboo", "forbid", "prohibit", "avoid", "禁忌", "禁止", "忌用"))
            _collect_taboo_strings(v, out, explicit_field=explicit_field or is_taboo_key)


def _extract_personal_taboos(state: dict, course: dict, *, max_items: int = 6) -> list[str]:
    found: list[str] = []
    student = get(state, "student", "current", False) or {}

    for explicit_key in ("personal_taboos", "taboos", "expression_taboos"):
        if explicit_key in student:
            _collect_taboo_strings(student[explicit_key], found, explicit_field=True)

    pref_body = student.get("preferences_body")
    if not isinstance(pref_body, str):
        pref_body = student.get("preferences") if isinstance(student.get("preferences"), str) else ""
    if pref_body:
        for heading, section_body in _split_sections(pref_body):
            heading_low = heading.lower()
            in_taboo_section = any(kw in heading_low for kw in _TABOO_HEADING_KEYWORDS)
            _collect_taboo_strings(section_body, found, explicit_field=in_taboo_section)

    for k, v in student.items():
        if k in {"preferences_body", "preferences", "personal_taboos", "taboos", "expression_taboos"}:
            continue
        if isinstance(k, str) and any(t in k.lower() for t in ("taboo", "forbid", "avoid", "禁忌", "禁止")):
            _collect_taboo_strings(v, found, explicit_field=True)

    overlay_ids = []
    if course.get("teacher_overlay_id"):
        overlay_ids.append(course["teacher_overlay_id"])
    if "current" not in overlay_ids:
        overlay_ids.append("current")
    for oid in overlay_ids:
        overlay = get(state, "teacher_overlay", oid, False)
        if not overlay or (oid == "current" and "course_id" in overlay and course.get("teacher_overlay_id") != "current"):
            continue
        for container_key in ("preferences", "overrides", "items", "reason"):
            container = overlay.get(container_key)
            if isinstance(container, (dict, list, str)):
                _collect_taboo_strings(container, found, explicit_field=False)

    deduped: list[str] = []
    seen: set[str] = set()
    for item in found:
        if item and item not in seen:
            seen.add(item)
            deduped.append(item)
            if len(deduped) >= max_items:
                break
    return deduped


def _effective_modes(state: dict, course_id: str, course: dict, activity_id: str | None, activity: dict, cursor: dict) -> tuple[str, str]:
    student = get(state, "student", "current", False) or {}
    effective_learning_mode = activity.get("learning_mode", course.get("learning_mode"))
    default_delivery = "log_first" if course.get("course_type") == "mastery" and effective_learning_mode == "textbook" else "conversation"
    choices = []
    if isinstance(student.get("presentation"), dict):
        choices.append(student["presentation"].get("body_delivery"))
    if course.get("teacher_overlay_id"):
        overlay = get(state, "teacher_overlay", course["teacher_overlay_id"], False) or {}
        pres = (overlay.get("preferences") or {}).get("presentation") or (overlay.get("overrides") or {}).get("presentation") or overlay.get("presentation") or {}
        if isinstance(pres, dict):
            choices.append(pres.get("body_delivery"))
    body_delivery = next((m for m in reversed(choices) if m in {"log_first", "conversation", "direct_chat"}), default_delivery)

    active_session = None
    for row in state.get("objects", {}).values():
        if row.get("kind") == "session" and row["data"].get("status") == "active":
            if (activity_id and row["data"].get("activity_id") == activity_id) or row["data"].get("course_id") == course_id:
                active_session = (row["id"], row["data"])
                break

    ticket_mode = None
    if active_session:
        sid = active_session[0]
        for row in state.get("objects", {}).values():
            data = row.get("data") or {}
            if row.get("kind") == "ticket" and data.get("session_id") == sid and data.get("purpose") == "next_block" and data.get("status") == "issued":
                ticket_mode = data.get("teaching_mode")
                break
    if not ticket_mode and cursor.get("block_id"):
        blk = get(state, "block", cursor["block_id"], False) or {}
        ticket_mode = blk.get("teaching_mode")

    teaching_mode = (
        ticket_mode
        or ((active_session[1].get("teaching_mode")) if active_session else None)
        or course.get("teaching_mode")
        or student.get("teaching_mode")
        or "handout_guided"
    )
    return teaching_mode, body_delivery


def _build_body_delivery_guide(teaching_mode: str, body_delivery: str, lang: str) -> dict:
    zh = lang == "zh"
    if teaching_mode == "stepwise_qa":
        summary = (
            "stepwise_qa：先冻判据取票，每轮3-5行微步对话不写盘，走通核心后再 present+assess。"
            if zh else
            "stepwise_qa: freeze criterion & ticket first, 3-5 line turns with zero mid-writes, present+assess after core."
        )
    elif body_delivery == "log_first":
        summary = (
            "handout_guided+log_first：先 lesson-stage 写讲义，聊天只发三行短卡、禁重贴正文。"
            if zh else
            "handout_guided+log_first: stage to teaching_log.md first; send 3-line pointer card only, never repost prose."
        )
    else:
        summary = (
            "单步对话交付：每轮一块，例题首块只给题面等思路，确认一核一问。"
            if zh else
            "Direct conversation: one block per turn, problem statement only first for examples, one check question."
        )

    if body_delivery == "log_first":
        card_rule = (
            "①首行独立 teaching_log.md#L<body_line>；②一句路标（禁贴讲义正文/推导）；③单句门短问（例题只给题面，长证明走一支）。"
            if zh else
            "(1) line 1 teaching_log.md#L<body_line>; (2) 1-sentence signpost (no handout prose); (3) 1-sentence gate question (examples: statement only; proofs: one branch)."
        )
    else:
        card_rule = (
            "例题首块只给题面等思路，长证明一次走一支，末尾单句确认短问。"
            if zh else
            "Examples: statement only first; long proofs: one branch at a time; end with one question."
        )

    think_rule = (
        "学生说『我思考一下』：零推导/零提示/零追问/不凑单落盘，简短应答静候。"
        if zh else
        "On 'wait, let me think': zero derivation/hints/follow-ups/writes; acknowledge briefly and wait."
    )
    return {
        "teaching_mode": teaching_mode,
        "body_delivery": body_delivery,
        "summary": summary,
        "three_line_card": card_rule,
        "think_pause_rule": think_rule,
    }


def _activity_ordered_blocks(state: dict, activity_id: str, activity: dict) -> list[str]:
    ordered: list[str] = []
    prep_id = activity.get("preparation_id")
    if prep_id:
        prep = get(state, "preparation", prep_id, False) or {}
        lm_id = prep.get("lessonmap_id")
        if lm_id:
            lm = get(state, "lessonmap", lm_id, False) or {}
            ordered.extend(bid for bid in (lm.get("block_ids") or []) if get(state, "block", bid, False) is not None)
    seen = set(ordered)
    for bid, blk in sorted(_entities(state, "block").items()):
        if blk.get("activity_id") == activity_id and bid not in seen:
            ordered.append(bid)
            seen.add(bid)
    return ordered


def _build_current_criterion(state: dict, cursor: dict) -> dict | None:
    bid = cursor.get("block_id")
    if not bid:
        return None
    block = get(state, "block", bid, False)
    cid = (block or {}).get("criterion_id")
    if not cid:
        return None
    crit = get(state, "criterion", cid, False)
    if not crit or not isinstance(crit.get("rubric"), str):
        return None
    out = {"id": cid, "rubric": crit["rubric"]}
    if crit.get("subparts"):
        out["subparts"] = deepcopy(crit["subparts"])
    return out


def _build_continuation_orientation(
    state: dict,
    course_id: str,
    course: dict,
    activity_id: str | None,
    activity: dict,
    cursor: dict,
    *,
    same_session: bool,
    lang: str,
) -> dict | None:
    if same_session or not activity_id:
        return None
    if activity.get("status") != "ongoing" or activity.get("opening_confirmed") is not True:
        return None

    ordered_ids = _activity_ordered_blocks(state, activity_id, activity)
    current_bid = cursor.get("block_id")
    completed_all = []
    for bid in ordered_ids:
        blk = get(state, "block", bid, False) or {}
        if blk.get("coverage") == "covered" or (
            blk.get("status") in {"understood", "feeling_recorded"} and bid != current_bid
        ):
            completed_all.append({"id": bid, "title": blk.get("teacher_title") or bid})

    capped = completed_all[-12:]
    current_blk = get(state, "block", current_bid, False) or {} if current_bid else {}
    index = (ordered_ids.index(current_bid) + 1) if current_bid in ordered_ids else None
    position = {
        "block_id": current_bid,
        "title": current_blk.get("teacher_title") or cursor.get("position"),
        "index": index,
        "total_blocks": len(ordered_ids),
        "waiting_for": cursor.get("waiting_for"),
    }
    if len(completed_all) > 12:
        position["completed_total"] = len(completed_all)
        position["omitted_completed_count"] = len(completed_all) - 12

    retest_gate = None
    try:
        from t2ag_next.domains.course.learning import class_start_gate
        retest_gate = class_start_gate(state, {"id": course_id, **course})
    except Exception:
        retest_gate = None

    zh = lang == "zh"
    if retest_gate and retest_gate != "none":
        handoff_prompt = (
            f"续讲定位：先2-3句交代停点、本节位置与课首抽查原因(gate={retest_gate})，再提问，禁冷抛裸题。"
            if zh else
            f"Continuation: give 2-3 sentences on saved stop, route position & retest reason (gate={retest_gate}) first; never cold-drop a bare question."
        )
    else:
        handoff_prompt = (
            "续讲定位：先2-3句交代已完成块与当前停点，再进入等待门，禁冷抛裸题。"
            if zh else
            "Continuation: give 2-3 sentences on completed blocks & current stop first; never cold-drop a bare question."
        )

    return {
        "completed_blocks": capped,
        "current_position": position,
        "handoff_prompt": handoff_prompt,
    }


def _build_pacing_reference(state: dict, course_id: str, current_aid: str | None) -> dict | None:
    lessons = [
        (aid, act)
        for aid, act in sorted(_entities(state, "activity").items())
        if act.get("course_id") == course_id and act.get("activity_type") == "lesson"
    ]
    if not lessons:
        return None

    completed_lessons = 0
    completed_counts: list[int] = []
    completed_char_lengths: list[int] = []
    all_char_lengths: list[int] = []
    current_lesson_blocks = 0

    for aid, act in lessons:
        bids = _activity_ordered_blocks(state, aid, act)
        lengths = [
            len(blk["body"])
            for bid in bids
            for blk in [get(state, "block", bid, False) or {}]
            if isinstance(blk.get("body"), str) and blk["body"]
        ]
        all_char_lengths.extend(lengths)
        if aid == current_aid:
            current_lesson_blocks = len(bids)
        if act.get("status") == "completed":
            completed_lessons += 1
            if bids:
                completed_counts.append(len(bids))
            completed_char_lengths.extend(lengths)

    if completed_lessons == 0 and current_lesson_blocks == 0 and not all_char_lengths:
        return None

    char_pool = completed_char_lengths or all_char_lengths
    avg_blocks = (
        round(sum(completed_counts) / len(completed_counts), 1)
        if completed_counts
        else float(current_lesson_blocks)
    )
    avg_chars = int(round(sum(char_pool) / len(char_pool))) if char_pool else 0
    return {
        "completed_lessons": completed_lessons,
        "avg_blocks_per_lesson": avg_blocks,
        "avg_body_chars": avg_chars,
        "current_lesson_blocks": current_lesson_blocks,
    }


def build_resume_floor(state: dict, course_id: str, *, same_session: bool, language: str | None = None) -> dict:
    """Build compact non-droppable teaching floor, criterion, orientation and pacing reference."""
    course = get(state, "course", course_id, False)
    if not course:
        return {}
    aid = course.get("current_activity_id")
    if course.get("course_type") in ("project", "praxis") and not aid and not course.get("teacher_id"):
        return {}
    lang = resolve_language(state, language)["language"]
    activity = (get(state, "activity", aid, False) or {}) if aid else {}
    cursor = (get(state, "cursor", aid, False) or {}) if aid else {}
    teaching_mode, body_delivery = _effective_modes(state, course_id, course, aid, activity, cursor)

    return {
        "teaching_floor": {
            "teacher_core_rules": _extract_teacher_core_rules(state, course),
            "personal_taboos": _extract_personal_taboos(state, course),
            "body_delivery_guide": _build_body_delivery_guide(teaching_mode, body_delivery, lang),
        },
        "current_criterion": _build_current_criterion(state, cursor),
        "continuation_orientation": _build_continuation_orientation(
            state, course_id, course, aid, activity, cursor, same_session=same_session, lang=lang
        ),
        "pacing_reference": _build_pacing_reference(state, course_id, aid),
    }


def slim_presentation_full(payload: dict) -> dict:
    """Mark presentation_full layers as already summarized in resume_floor without altering top-level keys or fixed rules."""
    out = deepcopy(payload)
    if isinstance(out.get("contract"), dict):
        out["contract"]["already_in_resume_floor"] = True
        out["contract"]["resume_floor_inlined"] = True
    if isinstance(out.get("teacher"), dict):
        teacher = out["teacher"]
        teacher["already_in_resume_floor"] = True
        teacher["resume_floor_inlined"] = True
    for part in ("teacher_overlay", "shared_teacher_overlay"):
        if isinstance(out.get(part), dict):
            layer = out[part]
            if layer.get("items") and layer.get("non_overridable") and "original_body" in layer:
                layer.pop("original_body", None)
            layer["already_in_resume_floor"] = True
    return out
