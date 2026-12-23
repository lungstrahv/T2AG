"""Lossless display classification for lesson readers; never learning facts."""
from __future__ import annotations

import hashlib
import json

from t2ag_next.core.model import get, require

SCHEMA = "t2ag.lesson-reader.v1"


def sha(value):
    return hashlib.sha256(value.encode("utf-8") if isinstance(value, str) else value).hexdigest()


def target_key(item):
    return item["block_id"], item.get("supplement_id")


def source_body(state, activity_id, item):
    block = get(state, "block", item["block_id"])
    require(block.get("activity_id") == activity_id, "LESSON_READER_PLAN", "A reader selection belongs to another lesson.")
    source = block
    if item.get("supplement_id") is not None:
        source = next((s for s in block.get("supplements", []) if s["id"] == item["supplement_id"]), None)
        require(source is not None, "LESSON_READER_PLAN", "The selected supplement is missing.")
    require(source["body_sha256"] == item.get("body_sha256") == sha(source["body"]),
            "LESSON_READER_SOURCE_CHANGED", "A classified original body changed; preserve the plan and reconcile it.")
    return source["body"]


def excerpts(item):
    return "".join(e["text"] for e in item["excerpts"])


def validate_plan(state, activity_id, plan, original):
    require(isinstance(plan, dict) and plan.get("schema") == SCHEMA and plan.get("activity_id") == activity_id,
            "LESSON_READER_PLAN", "Use a reader classification plan for this exact lesson.")
    require(plan.get("source_sha256") == sha(original), "LESSON_READER_SOURCE_CHANGED", "The mixed log differs from the reviewed source.")
    try:
        lines = original.decode("utf-8").splitlines(keepends=True)
    except UnicodeDecodeError:
        require(False, "LESSON_LOG_ENCODING", "Reconcile the source encoding before classification.")
    covered = set()
    targets = set()
    for name in ("legacy_readings", "legacy_records", "legacy_evidence"):
        rows = plan.get(name, [])
        require(isinstance(rows, list), "LESSON_READER_PLAN", "Classified legacy selections must be lists.")
        for item in rows:
            require(isinstance(item, dict) and isinstance(item.get("title"), str)
                    and isinstance(item.get("excerpts"), list) and item["excerpts"],
                    "LESSON_READER_PLAN", "Each legacy selection needs a title and exact excerpts.")
            require("source_label" not in item or isinstance(item["source_label"], str),
                    "LESSON_READER_PLAN", "A reviewed source display label must be a string.")
            for part in item["excerpts"]:
                first, last = part.get("start_line"), part.get("end_line")
                require(type(first) is int and type(last) is int and 1 <= first <= last <= len(lines)
                        and part.get("text") == "".join(lines[first - 1:last]),
                        "LESSON_READER_EXCERPT", "An excerpt differs from its exact source lines.")
                covered.update(range(first, last + 1))
            if name == "legacy_readings" and item.get("block_id") is not None:
                source_body(state, activity_id, item)
                key = target_key(item)
                require(key not in targets, "LESSON_READER_PLAN", "A teaching target has more than one display selection.")
                targets.add(key)
    partitions = plan.get("partitions", [])
    require(isinstance(partitions, list), "LESSON_READER_PLAN", "Body partitions must be a list.")
    for item in partitions:
        require(isinstance(item, dict) and isinstance(item.get("block_id"), str), "LESSON_READER_PLAN", "A partition needs a block identity.")
        key = target_key(item)
        require(key not in targets, "LESSON_READER_PLAN", "A target cannot be both replaced and partitioned.")
        targets.add(key)
        body = source_body(state, activity_id, item)
        segments = item.get("segments")
        require(isinstance(segments, list) and bool(segments)
                and all(isinstance(s, dict) and s.get("layer") in {"reader", "record", "evidence"}
                        and isinstance(s.get("text"), str) for s in segments)
                and "".join(s["text"] for s in segments) == body,
                "LESSON_READER_PARTITION", "Segments must preserve the complete exact original body in order.")
    missing = [n for n in range(1, len(lines) + 1) if n not in covered]
    ranges = []
    for n in missing:
        if ranges and ranges[-1][1] + 1 == n:
            ranges[-1][1] = n
        else:
            ranges.append([n, n])
    return {"source_lines": len(lines), "classified_lines": len(covered), "unclassified_line_ranges": ranges}


def selected_text(plan, block_id, source, supplement_id=None, *, layer="reader"):
    if plan:
        key = (block_id, supplement_id)
        for item in plan.get("legacy_readings", []):
            if item.get("block_id") is not None and target_key(item) == key:
                return excerpts(item) if layer == "reader" else ""
        for item in plan.get("partitions", []):
            if target_key(item) == key:
                return "".join(s["text"] for s in item["segments"] if s["layer"] == layer)
    return source if layer == "reader" else ""


def readable_sources(body, language):
    labels = list(dict.fromkeys(str(ref["locator"]) for ref in body.get("source_refs", []) if ref.get("locator")))
    return (("教材位置：" if language == "zh" else "Source: ") + "; ".join(labels) + "\n\n") if labels else ""


def render_stage_body(body, language):
    """A delivery copy always contains the entire ticket-bound original body."""
    prefix = "# " + body["title"] + "\n\n" + readable_sources(body, language)
    return prefix + body["body"] + "\n\n", len(prefix.encode("utf-8"))


def render_record(state, activity_id, blocks, plan, language, *, after_class=False):
    zh = language == "zh"
    choose = lambda cn, en: cn if zh else en
    activity = get(state, "activity", activity_id)
    text = "# " + str(activity.get("title") or activity_id) + choose(" · 学习记录\n\n", " · Learning record\n\n")
    text += choose("[返回讲义](teaching_log.md)\n\n", "[Lesson reader](teaching_log.md)\n\n")
    if after_class:
        from t2ag_next.projections.dialogue_export import after_class_link
        text += after_class_link(language)
    if activity.get('course_id') and get(state, 'course', activity['course_id'], False):
        from t2ag_next.projections.progress import course_progress, progress_markdown
        text += progress_markdown(course_progress(state, activity['course_id'], activity_id), language)
    from t2ag_next.domains.course.lesson_segments import route_markdown
    text += route_markdown(state, activity_id, language)
    cursor = get(state, "cursor", activity_id, False) or {}
    waiting = {"confirmation": choose("等待确认（理解、感受、疑问）", "Awaiting confirmation (comprehension, feelings, questions)"),
               "comprehension": choose("等待理解确认", "Awaiting comprehension response"),
               "feeling": choose("等待感受反馈", "Awaiting feelings"),
               "questions": choose("等待疑问处理", "Awaiting questions"),
               "authorization": choose("等待继续许可", "Awaiting permission")}
    if cursor.get("position"):
        text += choose("当前位置：", "Current position: ") + str(cursor["position"]) + "\n\n"
    if cursor.get("waiting_for"):
        text += waiting.get(cursor["waiting_for"], choose("当前等待：", "Waiting for: ") + cursor["waiting_for"]) + "\n\n"
    from t2ag_next.domains.course.learning import OPEN_GATES, gate_requests
    requests = gate_requests(state, activity_id) if cursor.get("waiting_for") in OPEN_GATES else None
    if requests:
        names = {"comprehension": choose("理解", "comprehension"), "feeling": choose("感受", "feeling"), "questions": choose("疑问", "questions")}
        marks = {"met": choose("已满足", "met"), "pending": choose("待满足", "pending")}
        text += choose("三项请求：", "Requests: ") + " · ".join(names[n] + " " + marks[requests[n]] for n in ("comprehension", "feeling", "questions")) + "\n\n"
    from t2ag_next.projections.views import _latest_activity_skeleton
    _, route = _latest_activity_skeleton(state, activity_id)
    if route:
        def sentence(value):
            words = value.strip()
            if not words or words.endswith(("。", "！", "？", ".", "!", "?")):
                return words
            return words + choose("。", ".")

        text += choose("## 本课路线摘要\n\n", "## Lesson route summary\n\n")
        text += sentence(route["selected_route"])
        if route.get("rationale"):
            text += choose("", " ") + sentence(route["rationale"])
        text += "\n\n"
        for origin in route["origins"]:
            text += "- " + origin["detail"] + choose("（", " (") + origin["source"] + choose("）", ")") + "\n"
        text += "\n"
        for item in route.get("deferred", []):
            text += choose("暂缓讨论「", "Set aside “") + item["item"] + choose("」。", "”.")
            if item.get("reason"):
                text += choose("", " ") + sentence(item["reason"])
            if item.get("revisit_when"):
                text += choose("重提条件是", " Revisit when ") + sentence(item["revisit_when"])
            text += "\n\n"
    for question in [e["data"] for e in state["objects"].values()
                     if e["kind"] == "question" and e["data"].get("activity_id") == activity_id]:
        text += choose("## 疑问记录\n\n", "## Question record\n\n") + str(question.get("text", "")) + "\n\n"
        text += (choose("已关闭", "Closed") if question.get("status") == "closed" else choose("待处理", "Pending")) + "\n\n"
        for answer in question.get("answers", []):
            teacher = answer.get("teacher") or {}
            label = choose("回答", "Answer")
            if teacher.get("source"):
                label += " · " + teacher["source"]
            text += "### " + label + "\n\n" + answer["text"] + "\n\n"
    for item in (plan or {}).get("legacy_records", []):
        text += "## " + item["title"] + "\n\n" + excerpts(item).strip() + "\n\n"
    statuses = {"presented": choose("已呈现，理解尚未确认", "Presented; comprehension not yet confirmed"),
                "understood": choose("理解已确认", "Comprehension confirmed"),
                "feeling_recorded": choose("已记录感受", "Feelings recorded"),
                "deferred": choose("学生暂缓", "Deferred by the learner"),
                "covered_deferred": choose("已覆盖·暂缓", "Covered · deferred")}
    verdicts = {"correct": choose("正确", "Correct"), "incorrect": choose("不正确", "Incorrect"), "uncertain": choose("尚不确定", "Uncertain")}
    for bid, block in blocks:
        text += "## " + block.get("teacher_title", bid) + "\n\n"
        status = "covered_deferred" if block.get("status") == "deferred" and block.get("coverage") == "covered" else block.get("status")
        if status in statuses:
            text += statuses[status] + "\n\n"
        if block.get("proceed"):
            names = {"feeling": choose("感受", "feeling"), "questions": choose("疑问", "questions")}
            defaulted = "、".join(names[n] for n in block["proceed"].get("defaulted", [])) if zh else ", ".join(names[n] for n in block["proceed"].get("defaulted", []))
            text += choose("老师放行：", "Teacher moved on: ") + block["proceed"].get("reason", "")
            text += (choose("（默认：", " (defaulted: ") + defaulted + choose("）", ")") if defaulted else "") + "\n\n"
        for sid, source in [(None, block)] + [(s["id"], s) for s in block.get("supplements", [])]:
            annotation = selected_text(plan, bid, source["body"], sid, layer="record")
            if annotation:
                text += choose("### 原正文中的记录\n\n", "### Record retained from original prose\n\n") + annotation.strip() + "\n\n"
        for response in block.get("responses", []):
            text += choose("### 学生原答\n\n", "### Learner answer\n\n") + response["answer"] + "\n\n"
        for judgment in block.get("judgments", []):
            corrected = judgment.get("corrects")
            heading = choose("### 教师判断\n\n", "### Teacher judgment\n\n")
            if corrected:
                raised = choose("学生提出", "raised by the learner") if judgment.get("initiated_by") == "learner" else choose("老师主动", "on the teacher's own reading")
                was = verdicts.get(corrected.get("verdict"), str(corrected.get("verdict", "")))
                heading = choose(f"### 教师更正（{raised}，原判：{was}）\n\n", f"### Teacher correction ({raised}; was: {was})\n\n")
            if judgment.get("latest_at_gate") is False:
                heading += choose("后来的原答取代了这一条，不作判定。\n\n", "A later answer replaced this one; it decides nothing.\n\n")
            if judgment.get("recovery"):
                if judgment["recovery"].get("action") == "comprehension.attribute_retrospective":
                    heading += choose("事后归属更正：判据晚于学生原答，呈现与评价为后续补存；原答和原判保留，不作独立测验证据。\n\n",
                                      "Retrospective attribution: the criterion followed the original answer; presentation and evaluation were recorded later. The answer and verdict are retained, not independent-assessment evidence.\n\n")
                else:
                    heading += choose("事后恢复评价：判据在呈现及原答之后补建，不作独立测验证据。\n\n",
                                      "Retrospective evaluation: the criterion was recovered after presentation and the original answer; this is not independent-assessment evidence.\n\n")
            text += heading + verdicts.get(judgment.get("verdict"), str(judgment.get("verdict", ""))) + "\n\n" + judgment.get("rationale", "") + "\n\n"
            if judgment.get("student"):
                text += judgment["student"].get("text", "") + "\n\n"
        for feeling in block.get("feelings", []):
            text += choose("### 感受与疑问\n\n", "### Feelings and questions\n\n") + feeling.get("student", {}).get("text", "") + "\n\n"
            dispositions = {"clear": choose("感受：清楚", "Feeling: clear"), "unclear": choose("感受：尚不清楚", "Feeling: unclear"),
                            "question": choose("感受：仍有疑问", "Feeling: question remains")}
            if feeling.get("disposition"):
                text += dispositions.get(feeling["disposition"], choose("反馈状态：", "Feedback: ") + feeling["disposition"]) + "\n\n"
        from t2ag_next.projections.evidence import episode_markdown
        for response in block.get('responses', []):
            if response.get('response_id'):
                text += episode_markdown(state, {'kind': 'block', 'id': bid,
                                                 'response_id': response['response_id']}, language)
    return text


def render_evidence(state, activity_id, blocks, plan, coverage):
    from t2ag_next.domains.course.lesson_segments import route_view
    data = {"schema": "t2ag.lesson-evidence.v1", "activity_id": activity_id,
            "revision": state["revision"], "blocks": [{"block_id": bid, **block} for bid, block in blocks],
            "cursor": get(state, "cursor", activity_id, False), "reader_plan": plan, "classification": coverage}
    route = route_view(state, activity_id)
    if route:
        data["lesson_route"] = route
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return json.dumps({"schema": "t2ag.lesson-evidence-file.v1", "payload_sha256": sha(payload),
                       "payload": data}, ensure_ascii=False, indent=2) + "\n"
