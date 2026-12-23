"""One refreshable lesson reading file, derived from committed classroom facts.

Manual text is retained byte for byte. Only our content-checked region is
replaceable; edits inside that region are a conflict, never permission to erase
them. Exact text in an explicitly identified legacy block can be referenced
without repeating it. This is a presentation surface, not a progress store.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

from t2ag_next.core.journal import Journal
from t2ag_next.core.localization import resolve_language
from t2ag_next.core.model import DomainError, get, parse_json, require


_PREFIX = "<!-- t2ag-lesson-log:v2:"
_BEGIN = re.compile(r"(?m)^<!-- t2ag-lesson-log:v[12]:begin ([0-9a-f]{64}) ([0-9a-f]{64}) -->\n")
_END = re.compile(r"(?m)^<!-- t2ag-lesson-log:v[12]:end ([0-9a-f]{64}) -->")
_RESERVED = re.compile(r"(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])$")
_STAGE_PREFIX = b"<!-- t2ag-lesson-stage:v1:"


def _sha(value):
    return hashlib.sha256(value.encode("utf-8") if isinstance(value, str) else value).hexdigest()


def _component(value, *, course=False, force=False, identity=None):
    # Conventional course codes and lesson names keep their existing paths.
    # Other case patterns get an identity suffix, preventing Windows aliases.
    ordinary = (value == value.upper()) if course else (value == value.lower())
    if (not force and ordinary and "--" not in value and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value)
            and not _RESERVED.fullmatch(value)):
        return value
    stem = re.sub(r"[^A-Za-z0-9_-]", "_", value)[:24].strip("_") or "item"
    return stem + "--" + _sha(identity or value)[:20]


def lesson_log_path(state, activity_id):
    """Return an instance-relative, course-isolated path without filesystem I/O."""
    activity = get(state, "activity", activity_id)
    require(activity.get("activity_type") == "lesson", "LESSON_LOG_ACTIVITY", "Choose a lesson activity.")
    course_id = activity.get("course_id")
    require(isinstance(course_id, str) and bool(course_id), "LESSON_LOG_COURSE", "A lesson needs its saved course identity.")
    get(state, "course", course_id)
    namespaced = activity_id.startswith(course_id + "/")
    local = activity_id[len(course_id) + 1:] if namespaced else activity_id
    require(bool(local), "LESSON_LOG_ACTIVITY", "A lesson needs a distinct local identity.")
    return Path("exports") / _component(course_id, course=True) / _component(
        local, force=not namespaced, identity="activity:" + activity_id) / "teaching_log.md"


def lesson_block_anchor(block_id):
    """Stable explicit HTML anchor, independent of translated titles."""
    return "t2ag-block-" + _sha(block_id)[:24]


def _presented(data):
    return bool(data.get("presented_in")) or data.get("status") in {"presented", "understood", "feeling_recorded"}


def _requests(entry):
    request = entry["request"]
    if request["action"] == "__journal_batch__":
        return request["payload"]["steps"]
    return (request,)


def _has_presentation(entries, consumed_by, identity):
    return any(request["action"] == "block.present" and request["request_id"] == consumed_by
               and all(request["payload"].get(field) == identity[field]
                       for field in ("ticket_id", "block_id", "session_id", "body_sha256"))
               for entry in entries for request in _requests(entry))


def _blocks(state, entries, activity_id):
    blocks = {e["id"]: e["data"] for e in state["objects"].values()
              if e["kind"] == "block" and e["data"].get("activity_id") == activity_id and _presented(e["data"])}
    first = {}
    for entry in entries:
        if entry["request"]["action"] == "__journal_batch__":
            # The physical effects are de-duplicated by first put, which may
            # have prepared the block many steps before its actual delivery.
            for request in _requests(entry):
                if request["action"] == "block.present":
                    block_id = request["payload"].get("block_id")
                    if block_id in blocks:
                        first.setdefault(block_id, None)
        for effect in entry["effects"]:
            if effect["kind"] == "block" and effect["id"] in blocks and _presented(effect["data"]):
                first.setdefault(effect["id"], None)
    require(set(first) == set(blocks), "LESSON_LOG_HISTORY", "Presented blocks need retained presentation history.")
    return [(bid, blocks[bid]) for bid in first]


def _split_existing(raw, activity_id):
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise DomainError("LESSON_LOG_ENCODING", "Preserve the existing non-UTF-8 log; reconcile its encoding before refresh.") from exc
    starts, ends = list(_BEGIN.finditer(text)), list(_END.finditer(text))
    if not starts and not ends:
        require("<!-- t2ag-lesson-log:" not in text, "LESSON_LOG_CONFLICT", "An incomplete managed marker needs manual reconciliation; the existing file was preserved.")
        return text, "", False
    require(len(starts) == len(ends) == 1, "LESSON_LOG_CONFLICT", "Ambiguous managed regions were preserved; reconcile them before refresh.")
    start, end = starts[0], ends[0]
    require(start.group(1) == end.group(1) == _sha(activity_id) and start.end() <= end.start(),
            "LESSON_LOG_CONFLICT", "The managed region belongs to another lesson or is malformed; the existing file was preserved.")
    require(_sha(text[start.end():end.start()]) == start.group(2), "LESSON_LOG_CONFLICT",
            "The generated lesson region was edited. Preserve those edits outside the managed region or reconcile them before refresh.")
    return text[:start.start()], text[end.end():], True


def _legacy_sections(text, block_id):
    """Only exact ID headings or the established lesson-body marker bind text.

    Paired markers delimit complete rendered output regardless of its headings.
    Unclosed legacy markers retain conservative heading boundaries. An ID
    heading ends at the next peer/ancestor heading. No title similarity is used.
    """
    headings = list(re.finditer(r"(?m)^(#{1,6})[ \t]+([^\n]+)$", text))
    markers = list(re.finditer(r"(?m)^<!-- lesson-body:([^\r\n]+) -->[ \t]*$", text))
    closing = list(re.finditer(r"(?m)^<!-- /lesson-body:([^\r\n]+) -->[ \t]*$", text))
    token = re.compile(r"(?<![A-Za-z0-9_./-])" + re.escape(block_id) + r"(?![A-Za-z0-9_./-])")
    for index, heading in enumerate(headings):
        if token.search(heading.group(2)):
            end = next((h.start() for h in headings[index + 1:] if len(h.group(1)) <= len(heading.group(1))), len(text))
            end = min(end, next((m.start() for m in markers if m.start() > heading.start()), len(text)))
            yield heading.start(), end
    for index, marker in enumerate(markers):
        if marker.group(1) != block_id:
            continue
        end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        close = next((m for m in closing if marker.end() <= m.start() < end), None)
        if close is not None:
            if close.start() < end and close.group(1) == block_id:
                yield marker.end(), close.start()
            # A mismatched/nested closing delimiter is not an old unclosed
            # section, and cannot authorize matching across another block.
            continue
        following = [h for h in headings if marker.end() <= h.start() < end]
        if following:
            level = len(following[0].group(1))
            end = next((h.start() for h in following[1:] if len(h.group(1)) <= level), end)
        yield marker.end(), end


def _legacy_match(manual, block_id, body):
    normalized = manual.replace("\r\n", "\n")
    needle = body.replace("\r\n", "\n")
    if not needle.strip():
        return None
    for start, end in _legacy_sections(normalized, block_id):
        found = normalized.find(needle, start, end)
        if found >= 0:
            return {"body_sha256": _sha(body), "start_line": normalized.count("\n", 0, found) + 1,
                    "end_line": normalized.count("\n", 0, found + len(needle)) + 1,
                    "match": "complete_text_in_exact_block_section_newlines_normalized"}
    return None


def _details(data, label):
    if not data:
        return ""
    value = json.dumps(data, ensure_ascii=False, indent=2)
    fence = "`" * max(3, 1 + max((len(m.group()) for m in re.finditer(r"`+", value)), default=0))
    return "\n<details><summary>" + label + "</summary>\n\n" + fence + "json\n" + value + "\n" + fence + "\n\n</details>\n\n"


def lesson_qa_anchor(question_id, answer_index):
    return "qa-" + _sha(f"{question_id}:{answer_index}")[:16]


def _collect_synced_answers(state, activity_id, presented_ids):
    by_block = {bid: [] for bid in presented_ids}
    unscoped = []
    all_items = []
    if not activity_id:
        return by_block, unscoped, all_items
    questions = sorted(
        (row["id"], row["data"])
        for row in state.get("objects", {}).values()
        if row.get("kind") == "question"
    )
    for qid, q in questions:
        if q.get("activity_id") != activity_id:
            continue
        for idx, ans in enumerate(q.get("answers", [])):
            if ans.get("sync_to_handout") is not True:
                continue
            requested_bid = ans.get("block_id") or q.get("block_id")
            bound_bid = requested_bid if requested_bid in by_block else None
            item = {
                "question_id": qid,
                "answer_index": idx,
                "question_text": str(q.get("text") or ""),
                "answer_text": str(ans.get("text") or ""),
                "block_id": bound_bid,
                "requested_block_id": requested_bid,
                "anchor": lesson_qa_anchor(qid, idx),
            }
            all_items.append(item)
            if bound_bid is not None:
                by_block[bound_bid].append(item)
            else:
                unscoped.append(item)
    return by_block, unscoped, all_items


def _render_qa_items(items, choose):
    chunk = ""
    for item in items:
        chunk += '<a id="' + item["anchor"] + '"></a>\n\n'
        q_text = item["question_text"].strip()
        a_text = item["answer_text"].strip()
        if q_text:
            chunk += choose("**问**：", "**Q**: ") + q_text + "\n\n"
        if a_text:
            chunk += a_text + "\n\n"
    return chunk


def _render(state, blocks, prefix, suffix, language, plan=None, *, after_class=False, activity_id=None):
    # Import lazily: views also consumes the public path/anchor helpers.
    from t2ag_next.projections.views import teaching_body
    from t2ag_next.projections.lesson_layers import excerpts, readable_sources, selected_text
    zh = language == "zh"
    choose = lambda cn, en: cn if zh else en
    resolved_aid = activity_id or (blocks[0][1].get("activity_id") if blocks else None)
    presented_ids = [bid for bid, _ in blocks]
    by_block, unscoped, all_synced = _collect_synced_answers(state, resolved_aid, presented_ids)
    text = choose("[学习记录](learning_record.md)\n\n", "[Learning record](learning_record.md)\n\n")
    if after_class:
        from t2ag_next.projections.dialogue_export import after_class_link
        text += after_class_link(language)
    if resolved_aid:
        from t2ag_next.domains.course.lesson_segments import route_markdown
        text += route_markdown(state, resolved_aid, language)
    for item in (plan or {}).get("legacy_readings", []):
        if item.get("block_id") is None:
            text += "## " + item["title"] + "\n\n" + excerpts(item).strip() + "\n\n"
    retained = []
    for bid, block in blocks:
        body = teaching_body(state, bid)
        override = next((item for item in (plan or {}).get("legacy_readings", [])
                         if item.get("block_id") == bid and item.get("supplement_id") is None), None)
        title = override["title"] if override else body["title"]
        text += '<a id="' + lesson_block_anchor(bid) + '"></a>\n\n## ' + title + "\n\n"
        if override and "source_label" in override:
            if override["source_label"]:
                text += choose("教材位置：", "Source: ") + override["source_label"] + "\n\n"
        else:
            text += readable_sources(body, language)
        for kind, ident, content in [("body", bid, body["body"])] + [
                ("supplement", s["id"], s["body"]) for s in body["supplements"]]:
            content = selected_text(plan, bid, content, ident if kind == "supplement" else None)
            if not content.strip():
                continue
            if kind == "supplement":
                text += choose("### 补充解释\n\n", "### Supplement\n\n")
            match = None
            for region, manual in (("before_managed_region", prefix), ("after_managed_region", suffix)):
                found = _legacy_match(manual, bid, content)
                if found:
                    match = {"manual_region": region, **found}
                    break
            if match:
                retained.append({"block_id": bid, "kind": kind, "id": ident, **match})
            else:
                text += content + "\n\n"
        if by_block.get(bid):
            text += choose("### 答疑澄清\n\n", "### Q&A clarification\n\n")
            text += _render_qa_items(by_block[bid], choose)
    if not blocks:
        text += choose("本课尚无已呈现正文。\n\n", "No presented body has been saved for this lesson.\n\n")
    if unscoped:
        text += choose("## 答疑澄清\n\n", "## Q&A clarifications\n\n")
        text += _render_qa_items(unscoped, choose)
    return text, retained, all_synced


def _safe_target(target):
    for path in (target, *target.parents):
        require(not path.is_symlink() and not (path.exists() and getattr(path.lstat(), "st_file_attributes", 0) & 0x400),
                "VIEW_PATH", "Lesson exports cannot traverse symlinks or reparse points.")
    require(not target.exists() or target.is_file(), "VIEW_PATH", "The lesson log destination must be a regular file.")


def _staged_body(raw, ticket_id, identity, body_bytes):
    """Recover a complete, unchanged delivery copy, never infer permission."""
    token = _sha(ticket_id).encode("ascii")
    opening = _STAGE_PREFIX + token + b" "
    closing = b"<!-- /t2ag-lesson-stage:v1:" + token + b" -->\n"
    if opening not in raw and closing not in raw:
        return None
    require(raw.count(opening) == raw.count(closing) == 1, "LESSON_STAGE_CONFLICT",
            "The staged body markers are incomplete or ambiguous; preserve and reconcile the file.")
    start = raw.index(opening)
    header_end = raw.find(b" -->\n", start)
    end = raw.index(closing)
    require((start == 0 or raw[start - 1:start] == b"\n") and start < header_end < end,
            "LESSON_STAGE_CONFLICT", "The staged body boundary was edited; preserve the file.")
    try:
        meta = parse_json(raw[start + len(opening):header_end])
    except DomainError as exc:
        raise DomainError("LESSON_STAGE_CONFLICT", "The staged body receipt was edited; preserve the file.") from exc
    require(isinstance(meta, dict) and all(meta.get(k) == v for k, v in identity.items())
            and meta.get("render_language") in {"zh", "en"}
            and all(isinstance(meta.get(k), str) and re.fullmatch(r"[0-9a-f]{64}", meta[k])
                    for k in ("content_sha256", "render_sha256")),
            "LESSON_STAGE_CONFLICT", "The staged body receipt does not match this ticket and body.")
    content_start = header_end + len(b" -->\n")
    section = raw[content_start:end]
    body_open = ("<!-- lesson-body:" + identity["block_id"] + " -->\n").encode("utf-8")
    body_close = ("<!-- /lesson-body:" + identity["block_id"] + " -->\n").encode("utf-8")
    require(section.startswith(body_open) and section.endswith(body_close), "LESSON_STAGE_CONFLICT",
            "The staged body section was edited; preserve the file.")
    rendered = section[len(body_open):-len(body_close)]
    require(_sha(rendered) == meta["render_sha256"], "LESSON_STAGE_CONFLICT",
            "The staged body was edited; preserve it instead of appending a replacement.")
    body_offset = meta.get("body_offset")
    require(type(body_offset) is int and body_offset >= 0
            and rendered[body_offset:body_offset + len(body_bytes)] == body_bytes,
            "LESSON_STAGE_CONFLICT", "The staged copy is missing the complete authorized body.")
    return {"metadata": meta, "rendered": rendered, "offset": content_start + len(body_open),
            "start": start, "end": end + len(closing)}


def stage_lesson_body(instance, ticket_id, *, language=None, page_turn=None,
                      require_log_first=False, require_issued=False):
    """Append an authorized body without changing a gate or claiming delivery.

    The host must expose the returned file before recording block.present.
    A spent ticket can recover only an unchanged existing copy and its receipt;
    it cannot create or repair a reading copy or authorize further teaching.
    """
    from t2ag_next.service.execute import dispatch
    from t2ag_next.projections.views import teaching_body
    from t2ag_next.projections.lesson_layers import render_stage_body

    store = Journal(instance)
    with store._lock():
        state, entries = store._read_locked()[:2]
        ticket = get(state, "ticket", ticket_id)
        require(ticket.get("purpose") == "next_block" and ticket.get("status") in {"issued", "consumed"},
                "TICKET_SPENT", "An issued next-block ticket or its unchanged staged receipt is required.")
        require(not require_issued or ticket.get("status") == "issued", "TICKET_SPENT",
                "A new classroom reply needs an unspent ticket; use lesson-stage for historical receipt recovery.")
        activity_id, block_id, session_id = (ticket.get(k) for k in ("activity_id", "block_id", "session_id"))
        body = teaching_body(state, block_id)
        block = get(state, "block", block_id)
        session = get(state, "session", session_id)
        require(body["activity_id"] == activity_id == session.get("activity_id"), "TICKET_SCOPE",
                "Permission must cover this session, lesson and block.")
        require(ticket.get("body_sha256") == body["body_sha256"], "TICKET_BODY_STORED_INVALID",
                "The saved body differs from the authorized body.")
        require(not any(c in block_id for c in ("\r", "\n", "-->")), "LESSON_STAGE_IDENTITY",
                "This block identity cannot be represented by a lesson-body marker.")
        render_language = resolve_language(state, language)["language"]
        identity = {"ticket_id": ticket_id, "activity_id": activity_id, "block_id": block_id,
                    "session_id": session_id, "body_sha256": body["body_sha256"]}
        spent = ticket["status"] == "consumed"
        if spent:
            require(_has_presentation(entries, ticket.get("consumed_by"), identity)
                    and block.get("presented_in") == session_id and _presented(block),
                    "TICKET_SPENT", "A spent ticket needs its matching saved presentation history.")
        else:
            payload = {k: identity[k] for k in ("ticket_id", "block_id", "session_id", "body_sha256")}
            if page_turn is not None:
                payload["page_turn"] = page_turn
            # Planning returns proposed effects only. Discard them: staging is
            # not an observation of learner delivery and must never apply them.
            dispatch(state, {"action": "block.present", "payload": payload,
                "actor": {"role": "system", "source": "lesson-stage preflight",
                          "text": "Validate permission only; no delivery or presentation is asserted."},
                "expected": {k: v["version"] for k, v in state["objects"].items()}})

        course_id = get(state, "activity", activity_id)["course_id"]
        course_obj = get(state, "course", course_id, False) or {}
        activity_obj = get(state, "activity", activity_id, False) or {}
        cursor_obj = get(state, "cursor", activity_id, False) or {}
        from t2ag_next.projections.resume_floor import _effective_modes
        from t2ag_next.service.navigation import build_chat_delivery_floor
        eff_mode, eff_delivery = _effective_modes(state, course_id, course_obj, activity_id, activity_obj, cursor_obj)
        if ticket.get("teaching_mode"):
            eff_mode = ticket["teaching_mode"]
        require(not require_log_first or (eff_delivery == "log_first" and eff_mode == "handout_guided"),
                "CLASSROOM_REPLY_MODE", "The three-line handout reply requires log_first and handout_guided delivery.")

        target = store.root / lesson_log_path(state, activity_id)
        _safe_target(target)
        old = target.read_bytes() if target.exists() else None
        # Keep export's existing conflict policy; never normalize a checksum.
        prefix, suffix, has_managed = _split_existing(old or b"", activity_id)
        body_bytes = body["body"].encode("utf-8")
        staged = _staged_body(old or b"", ticket_id, identity, body_bytes)
        original_delivery = None
        if staged is None and spent:
            stage_archive = target.parent / "evidence" / ("staged-" + _sha(ticket_id) + ".md")
            _safe_target(stage_archive)
            if stage_archive.exists():
                archived = stage_archive.read_bytes()
                recovered = _staged_body(archived, ticket_id, identity, body_bytes)
                require(recovered is not None, "LESSON_STAGE_CONFLICT", "The archived stage copy is missing its verified receipt.")
                archive_header = archived.split(b"\n", 1)[0]
                require(archive_header.startswith(b"<!-- t2ag-stage-archive:v1 ") and archive_header.endswith(b" -->"),
                        "LESSON_STAGE_CONFLICT", "The archived delivery location is malformed.")
                original_delivery = parse_json(archive_header[len(b"<!-- t2ag-stage-archive:v1 "):-len(b" -->")])
                target, old, staged = stage_archive, archived, recovered
                prefix, suffix, has_managed = _split_existing(old, activity_id)
        if staged is None and spent:
            # Separation may have moved an old mixed delivery copy into its
            # immutable archive. Recover that receipt, never stage it anew.
            _, _, archive = _load_plan(state, activity_id, target.parent)
            if archive is not None:
                archived = archive.read_bytes()
                recovered = _staged_body(archived, ticket_id, identity, body_bytes)
                if recovered is not None:
                    target, old, staged = archive, archived, recovered
                    prefix, suffix, has_managed = _split_existing(old, activity_id)
        if staged and has_managed:
            require(staged["end"] <= len(prefix.encode("utf-8"))
                    or staged["start"] >= len(old) - len(suffix.encode("utf-8")),
                    "LESSON_STAGE_CONFLICT", "A staged reading copy must remain outside the generated region.")
        updated = staged is None
        if staged is None:
            require(not spent, "TICKET_SPENT", "A spent ticket cannot create or restore a staged body.")
            rendered_text, body_offset = render_stage_body(body, render_language)
            rendered = rendered_text.encode("utf-8")
            meta = {**identity, "content_sha256": body["content_sha256"],
                    "render_language": render_language, "render_sha256": _sha(rendered), "body_offset": body_offset,
                    "reader_stage": True}
            token = _sha(ticket_id).encode("ascii")
            header = _STAGE_PREFIX + token + b" " + json.dumps(meta, ensure_ascii=True, sort_keys=True).encode("ascii") + b" -->\n"
            section = (("<!-- lesson-body:" + block_id + " -->\n").encode("utf-8") + rendered
                       + ("<!-- /lesson-body:" + block_id + " -->\n").encode("utf-8"))
            trailer = b"<!-- /t2ag-lesson-stage:v1:" + token + b" -->\n"
            # No text-mode round trip of the existing file: CRLF, LF, BOM,
            # manual regions and the generated region retain identical bytes.
            separator = b"" if not old or old.endswith(b"\n\n") else b"\n\n"
            content = (old or b"") + separator + header + section + trailer
            _split_existing(content, activity_id)
            staged = _staged_body(content, ticket_id, identity, body_bytes)
            target.parent.mkdir(parents=True, exist_ok=True)
            _safe_target(target)
            fd, temporary = tempfile.mkstemp(prefix=".lesson-stage-", dir=target.parent)
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(content); handle.flush(); os.fsync(handle.fileno())
                require((target.read_bytes() if target.exists() else None) == old, "LESSON_LOG_CONFLICT",
                        "The lesson log changed during staging; the external edit was preserved.")
                _safe_target(target)
                os.replace(temporary, target)
                store._directory_sync(target.parent)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
        else:
            content = old
            require(spent or staged["metadata"]["content_sha256"] == body["content_sha256"],
                    "LESSON_STAGE_CONFLICT", "The authorized reading content changed after staging; preserve the original copy.")
        body_line = content.count(b"\n", 0, staged["offset"] + staged["metadata"]["body_offset"]) + 1
        delivery_floor = build_chat_delivery_floor(
            path=str(target),
            body_line=body_line,
            body_delivery=eff_delivery,
            teaching_mode=eff_mode,
            language=staged["metadata"]["render_language"],
        )
        return {"ok": True, "path": str(target), **identity,
                "course_id": course_id,
                "body_line": body_line, "content_sha256": staged["metadata"]["content_sha256"],
                "render_language": staged["metadata"]["render_language"],
                "render_sha256": staged["metadata"]["render_sha256"], "file_sha256": _sha(content),
                "updated": updated, "historical_receipt": spent,
                "original_delivery": original_delivery,
                "ticket_status": ticket["status"], "ticket_consumed": False,
                "saved_facts_changed": False, "presentation_proven": False,
                "chat_delivery_floor": delivery_floor}


def export_lesson_log(instance, activity_id, *, language=None):
    """Refresh separate reading surfaces; leave journal and learning gates intact."""
    store = Journal(instance)
    with store._lock():
        state, entries = store._read_locked()[:2]
        return _export_locked(store, state, entries, activity_id, language)


def _atomic_write(store, target, content, old):
    _safe_target(target)
    if old == content:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    _safe_target(target)
    fd, temporary = tempfile.mkstemp(prefix=".lesson-log-", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content); handle.flush(); os.fsync(handle.fileno())
        require((target.read_bytes() if target.exists() else None) == old, "LESSON_LOG_CONFLICT",
                "The export changed during refresh; the external edit was preserved.")
        _safe_target(target)
        os.replace(temporary, target)
        store._directory_sync(target.parent)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return True


def _immutable_write(store, target, content):
    _safe_target(target)
    old = target.read_bytes() if target.exists() else None
    require(old is None or old == content, "LESSON_READER_ARCHIVE_CONFLICT", "An existing evidence file differs; preserve it and reconcile the conflict.")
    return _atomic_write(store, target, content, old)


def _load_plan(state, activity_id, directory):
    from t2ag_next.projections.lesson_layers import validate_plan
    path = directory / "evidence" / "reader-plan.json"
    _safe_target(path)
    if not path.exists():
        return None, None, None
    plan = parse_json(path.read_bytes())
    digest = plan.get("source_sha256") if isinstance(plan, dict) else None
    require(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest), "LESSON_READER_PLAN", "The reader plan needs a safe source digest.")
    archive = directory / "evidence" / ("mixed-log-" + digest + ".md")
    _safe_target(archive)
    require(archive.is_file(), "LESSON_READER_ARCHIVE_MISSING", "The classified mixed-log archive is missing.")
    coverage = validate_plan(state, activity_id, plan, archive.read_bytes())
    require(not coverage["unclassified_line_ranges"], "LESSON_READER_UNCLASSIFIED",
            "The installed reader plan leaves source lines unclassified; preserve the current reader and reconcile the plan.")
    return plan, coverage, archive


def _reader_header(state, activity_id):
    activity = get(state, "activity", activity_id)
    return "# " + str(activity.get("title") or activity_id) + "\n\n"


def _unknown_manual(prefix, suffix, header):
    """Only our exact header and verified pure stage copies are known reader text."""
    text = prefix + suffix
    stage = re.compile(r"(?ms)^<!-- t2ag-lesson-stage:v1:([0-9a-f]{64}) (.*?) -->\n(.*?)^<!-- /t2ag-lesson-stage:v1:\1 -->\n")
    def remove(match):
        try:
            meta = parse_json(match.group(2))
            bid = meta["block_id"]
            opening, closing = "<!-- lesson-body:" + bid + " -->\n", "<!-- /lesson-body:" + bid + " -->\n"
            section = match.group(3)
            if (meta.get("reader_stage") is True and section.startswith(opening) and section.endswith(closing)
                    and _sha(section[len(opening):-len(closing)]) == meta.get("render_sha256")):
                return ""
        except (DomainError, KeyError, TypeError):
            pass
        return match.group(0)
    text = stage.sub(remove, text)
    if text.startswith(header):
        text = text[len(header):]
    return bool(text.strip())


def _managed_text(activity_id, body, prefix="", suffix="\n"):
    separator = "" if not prefix or prefix.endswith("\n\n") else "\n\n"
    begin = _PREFIX + "begin " + _sha(activity_id) + " " + _sha(body) + " -->\n"
    end = _PREFIX + "end " + _sha(activity_id) + " -->"
    return prefix + separator + begin + body + end + suffix, prefix + separator + begin, end


def _consolidate_stages(state, entries, activity_id, target, raw, prefix, suffix):
    """Move only fully verified, consumed pure delivery copies to evidence."""
    removals, archives = [], []
    prefix_end, suffix_start = len(prefix.encode("utf-8")), len(raw) - len(suffix.encode("utf-8"))
    headers = re.finditer(rb"(?m)^<!-- t2ag-lesson-stage:v1:([0-9a-f]{64}) (.*?) -->\n", raw)
    for header in headers:
        meta = parse_json(header.group(2))
        if not isinstance(meta, dict) or meta.get("reader_stage") is not True:
            continue
        ticket_id = meta.get("ticket_id")
        require(isinstance(ticket_id, str), "LESSON_STAGE_CONFLICT", "The pure stage receipt has no ticket identity.")
        ticket = get(state, "ticket", ticket_id)
        if ticket.get("status") != "consumed":
            continue
        block_id = ticket.get("block_id")
        block = get(state, "block", block_id)
        identity = {"ticket_id": ticket_id, "activity_id": activity_id, "block_id": block_id,
                    "session_id": ticket.get("session_id"), "body_sha256": block.get("body_sha256")}
        require(ticket.get("purpose") == "next_block" and ticket.get("activity_id") == activity_id
                and ticket.get("body_sha256") == block.get("body_sha256")
                and block.get("presented_in") == ticket.get("session_id") and _presented(block),
                "LESSON_STAGE_CONFLICT", "A staged copy has no matching saved presentation.")
        require(_has_presentation(entries, ticket.get("consumed_by"), identity),
                "LESSON_STAGE_CONFLICT", "A staged copy lacks its original presentation receipt.")
        staged = _staged_body(raw, ticket_id, identity, block["body"].encode("utf-8"))
        require(staged is not None and (staged["end"] <= prefix_end or staged["start"] >= suffix_start),
                "LESSON_STAGE_CONFLICT", "The delivery copy overlaps the managed reader.")
        original = {"path": str(target), "body_line": raw.count(b"\n", 0, staged["offset"] + meta["body_offset"]) + 1,
                    "file_sha256": _sha(raw), "render_sha256": meta["render_sha256"]}
        archive_header = b"<!-- t2ag-stage-archive:v1 " + json.dumps(original, ensure_ascii=True, sort_keys=True).encode("ascii") + b" -->\n"
        archives.append((target.parent / "evidence" / ("staged-" + _sha(ticket_id) + ".md"),
                         archive_header + raw[staged["start"]:staged["end"]]))
        removals.append((staged["start"], staged["end"]))
    def clean(part, offset):
        content = part.encode("utf-8")
        for start, end in sorted(removals, reverse=True):
            if offset <= start and end <= offset + len(content):
                content = content[:start - offset] + content[end - offset:]
        return content.decode("utf-8")
    return clean(prefix, 0), clean(suffix, suffix_start), archives


def _export_locked(store, state, entries, activity_id, language):
    from t2ag_next.projections.dialogue_export import prepare_dialogue_page, render_after_class
    from t2ag_next.projections.lesson_layers import render_evidence, render_record, selected_text
    target = store.root / lesson_log_path(state, activity_id)
    _safe_target(target)
    old = target.read_bytes() if target.exists() else None
    plan, coverage, archive = _load_plan(state, activity_id, target.parent)
    migrating = bool(plan and old is not None and _sha(old) == plan["source_sha256"])
    require(not plan or migrating or old is None or b"<!-- t2ag-lesson-log:v2:begin " in old,
            "LESSON_READER_SOURCE_CHANGED", "The reviewed source changed before reader publication; preserve the edit and reconcile the plan.")
    prefix, suffix, managed_before = ("", "", False) if migrating else _split_existing(old or b"", activity_id)
    stage_archives = []
    if old and not migrating and b"<!-- t2ag-lesson-log:v1:" not in old:
        prefix, suffix, stage_archives = _consolidate_stages(state, entries, activity_id, target, old, prefix, suffix)
    render_language = resolve_language(state, language)["language"]
    blocks = _blocks(state, entries, activity_id)
    header = _reader_header(state, activity_id)
    needs_migration = not migrating and (_unknown_manual(prefix, suffix, header)
                      or (old is not None and b"<!-- t2ag-lesson-log:v1:" in old))
    after_class = render_after_class(state, activity_id, language=render_language)
    discussion = target.with_name("after_class.md")
    if after_class is not None:
        discussion_body, discussion_old = prepare_dialogue_page(discussion, "after-class:" + activity_id, after_class)
    body, retained, all_synced = _render(
        state, blocks, prefix, suffix, render_language, plan, after_class=after_class is not None, activity_id=activity_id
    )
    if not prefix.strip():
        prefix = header
    text, before_body, end = _managed_text(activity_id, body, prefix, suffix if managed_before else suffix + "\n")
    suffix_line_offset = (before_body + body + end).count("\n")
    for match in retained:
        offset = suffix_line_offset if match["manual_region"] == "after_managed_region" else 0
        match["absolute_start_line"] = offset + match["start_line"]
        match["absolute_end_line"] = offset + match["end_line"]
    content = text.encode("utf-8")
    # An old generated mixed region is itself reviewed migration input.
    if old is not None and not plan and b"<!-- t2ag-lesson-log:v1:" in old:
        content, text = old, old.decode("utf-8")
    record = target.with_name("learning_record.md")
    _safe_target(record)
    record_old = record.read_bytes() if record.exists() else None
    record_prefix, record_suffix, record_managed = _split_existing(record_old or b"", activity_id)
    record_body = render_record(state, activity_id, blocks, plan, render_language, after_class=after_class is not None)
    record_text = _managed_text(activity_id, record_body, record_prefix, record_suffix if record_managed else record_suffix + "\n")[0]
    evidence_body = render_evidence(state, activity_id, blocks, plan, coverage).encode("utf-8")
    evidence = target.parent / "evidence" / "lesson.json"
    _safe_target(evidence)
    evidence_old = evidence.read_bytes() if evidence.exists() else None
    if evidence_old is not None:
        previous = parse_json(evidence_old)
        require(isinstance(previous, dict) and previous.get("schema") == "t2ag.lesson-evidence-file.v1"
                and previous.get("payload_sha256") == _sha(json.dumps(previous.get("payload"), ensure_ascii=False, sort_keys=True, separators=(",", ":"))),
                "LESSON_EVIDENCE_CONFLICT", "The generated evidence was edited; preserve it before refreshing.")
    # Every dependent surface is prepared before replacing the stable reader.
    # A failed multi-file refresh is retryable; no file publication is a fact.
    for archive_path, archive_content in stage_archives:
        _immutable_write(store, archive_path, archive_content)
    evidence_changed = _atomic_write(store, evidence, evidence_body, evidence_old)
    record_changed = _atomic_write(store, record, record_text.encode("utf-8"), record_old)
    discussion_changed = (after_class is not None
                          and _atomic_write(store, discussion, discussion_body, discussion_old))
    changed = _atomic_write(store, target, content, old)
    cursor = get(state, "cursor", activity_id, False) or {}
    current_id, current = cursor.get("block_id"), None
    if current_id in {bid for bid, _ in blocks}:
        anchor = lesson_block_anchor(current_id)
        offset = text.index('<a id="' + anchor + '">', len(before_body))
        current = {"block_id": current_id, "anchor": anchor, "line": text.count("\n", 0, offset) + 1}
        preserved = next((m for m in retained if m["block_id"] == current_id and m["kind"] == "body"), None)
        if preserved:
            current["body_line"] = preserved["absolute_start_line"]
        else:
            block = get(state, "block", current_id)
            shown = selected_text(plan, current_id, block["body"])
            found = text.find(shown, offset) if shown else offset
            current["body_line"] = text.count("\n", 0, found if found >= 0 else offset) + 1
    synced_answers = {}
    for item in all_synced:
        qa_offset = text.find('<a id="' + item["anchor"] + '">', len(before_body))
        if qa_offset < 0:
            continue
        anchor_line = text.count("\n", 0, qa_offset) + 1
        entry = {
            "question_id": item["question_id"],
            "answer_index": item["answer_index"],
            "block_id": item["block_id"],
            "anchor": item["anchor"],
            "line": anchor_line,
            "body_line": anchor_line + 2,
            "path": str(target),
        }
        qid = item["question_id"]
        if qid in synced_answers:
            history = list(synced_answers[qid].get("history") or [
                {k: v for k, v in synced_answers[qid].items() if k != "history"}
            ])
            history.append(dict(entry))
            entry["history"] = history
        synced_answers[qid] = entry
    return {"ok": True, "path": str(target), "record_path": str(record), "evidence_path": str(evidence),
            "activity_id": activity_id, "course_id": get(state, "activity", activity_id)["course_id"],
            "current_block": current, "block_ids": [bid for bid, _ in blocks],
            "synced_answers": synced_answers,
            "render_language": render_language, "render_sha256": _sha(content), "updated": changed,
            "record_updated": record_changed, "evidence_updated": evidence_changed,
            **({"after_class_path": str(discussion), "after_class_updated": discussion_changed}
               if after_class is not None else {}),
            "needs_migration": needs_migration, "reader_separated": not needs_migration,
            "classification": coverage, "archive_path": str(archive) if archive else None,
            "manual_content_preserved": bool(old), "retained_exact_text": retained,
            "saved_facts_changed": False, "presentation_proven": False}


def migrate_lesson_reader(instance, activity_id, plan, *, language=None):
    """Archive an exact reviewed mixed log and install its display-only plan.

    Archive and plan are immutable. If later publication fails, the same plan
    can recover from those files; the stable reader is replaced last. Existing
    issued next-block permission must be resolved before migrating its file.
    """
    from t2ag_next.projections.lesson_layers import validate_plan
    store = Journal(instance)
    with store._lock():
        state, entries = store._read_locked()[:2]
        target = store.root / lesson_log_path(state, activity_id)
        _safe_target(target)
        require(target.is_file(), "LESSON_READER_SOURCE_MISSING", "The mixed lesson log is missing.")
        require(not any(e["kind"] == "ticket" and e["data"].get("activity_id") == activity_id
                        and e["data"].get("purpose") == "next_block" and e["data"].get("status") == "issued"
                        for e in state["objects"].values()), "LESSON_READER_TICKET_PENDING",
                "Resolve the existing next-block permission before migrating its reading file; it was not revoked.")
        installed, _, archive = _load_plan(state, activity_id, target.parent)
        if installed is not None:
            require(installed == plan, "LESSON_READER_PLAN_CONFLICT", "A different classification plan is already installed.")
        else:
            original = target.read_bytes()
            coverage = validate_plan(state, activity_id, plan, original)
            require(not coverage["unclassified_line_ranges"], "LESSON_READER_UNCLASSIFIED",
                    "Classify every source line before migration; the original log was preserved.")
            archive = target.parent / "evidence" / ("mixed-log-" + plan["source_sha256"] + ".md")
            _immutable_write(store, archive, original)
            require(target.read_bytes() == original, "LESSON_LOG_CONFLICT", "The source changed after archiving; preserve the new edit and review it.")
            _immutable_write(store, target.parent / "evidence" / "reader-plan.json",
                             (json.dumps(plan, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        result = _export_locked(store, state, entries, activity_id, language)
        result.update(migrated=True, archive_path=str(archive), plan_path=str(target.parent / "evidence" / "reader-plan.json"))
        return result
