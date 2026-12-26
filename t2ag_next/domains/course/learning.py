"""Learning decisions as pure, version-checked plans.

Evidence and actors are attributed assertions, not host authentication. A scan
records a complete, identity-checked delivery receipt; this module cannot observe
the model's eyes or prevent an arbitrary host from sending unrecorded prose.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import json
import math
import random
import re

from t2ag_next.core.model import DomainError, fields, get, key, put, require, require_student, require_student_decision, version
from t2ag_next.domains.common import student_learning_day

from . import daily_retest, episode_evidence, retests, retest_targets
from .retests import (
    LEGACY_CYCLE_BASELINE_VERSION, RETEST_POLICIES, _aged_review, _aged_window, _class_check_handled,
    _course_has_open_mistakes, _legacy_retest_due, _lesson_mistake, _mistake,
    _require_fresh_retest, _retest_invalidate_duplicate, _retest_plan,
    _retest_policy, _retest_progress, _retest_skip, _use_aged_window, _variant,
    class_start_gate, class_start_retest, due_mistakes,
)
from .shared import (
    IMMUTABLE_KINDS, _class_anchor, _context, _course_activity, _list, _new,
    _number, _objects, _page_current, _question_mark, _read, _standing_judgment,
    _student_choice, _suspended_question_ids, _teacher, _text, _textbook,
    _timestamp, _unclosed_questions, digest, held_questions,
)


EXERCISE_CLOSURE_POLICIES = ("protocol", "hard")


def exercise_closure(state):
    """Per-problem closure in exercises (DEV13c-1 ◆3, ◆c): protocol unless the learner turned on the hard gate.

    Student level only; there is no course override or inherit.
    """
    student = get(state, "student", "current", False) or {}
    return student.get("exercise_problem_closure") if student.get("exercise_problem_closure") in EXERCISE_CLOSURE_POLICIES else "protocol"


def question_problem(question):
    """The problem a question is about: its own problem_id, else a backfilled reference (DEV13c-1 ◆i)."""
    return question.get("problem_id") or (question.get("problem_ref") or {}).get("problem_id")


LEGACY_PROBLEM_SOURCE = re.compile(r"Exercise\s+([A-Za-z0-9_-]+)\s*/\s*Q0*(\d+)")
LEGACY_ATTEMPT_TOKEN = re.compile(r"\bAT\d{4}\b")


def _legacy_label_ok(state, activity_id, exercise, label):
    """The old exercise label must be a heading of this exercise's or activity's preserved original."""
    heading = re.compile(r"(?m)^#+\s*" + re.escape(label) + r"(\s|·|$)")
    activity = get(state, "activity", activity_id, False) or {}
    return any(isinstance(body, str) and heading.search(body) for body in (exercise.get("original_body"), activity.get("original_body")))


def legacy_problem_ref(state, question_id):
    """Which problem an old question is about, by one fixed rule (DEV13c-1 ◆i); never guessed.

    Rule legacy_source_label: legacy 来源 "Exercise <label> / Q00N(k)", where <label> heads this exercise's
    original, names the unique problem whose legacy 题号 is N. Evidence: attempts cited in 完整记录 must contain
    that problem, and <label>-Q numbers in 关联 must agree; otherwise the result is a conflict and nothing is mapped.
    """
    q = get(state, "question", question_id)
    if q.get("problem_id"):
        return {"status": "explicit", "problem_id": q["problem_id"]}
    fields_ = q.get("legacy_fields") or {}
    match = LEGACY_PROBLEM_SOURCE.search(str(fields_.get("来源") or ""))
    if not match:
        return {"status": "unmapped", "reason": "no_legacy_exercise_source"}
    label, number = match.group(1), match.group(2)
    exercise = get(state, "exercise", q.get("activity_id"), False)
    if not exercise:
        return {"status": "unmapped", "reason": "not_an_exercise_question"}
    if not _legacy_label_ok(state, q["activity_id"], exercise, label):
        return {"status": "unmapped", "reason": "label_not_this_exercise", "label": label}
    candidates = sorted(pid for pid, problem in exercise.get("problems", {}).items()
                        if str((problem.get("legacy_fields") or {}).get("题号", "")).strip() == number)
    if len(candidates) != 1:
        return {"status": "unmapped", "reason": "no_unique_problem", "candidates": candidates}
    pid = candidates[0]
    evidence = {"source": fields_.get("来源")}
    for token in sorted(set(LEGACY_ATTEMPT_TOKEN.findall(str(fields_.get("完整记录") or "")))):
        attempt = get(state, "attempt", f"{q['activity_id']}/{token}", False)
        if attempt is None:
            continue
        evidence["attempt"] = f"{q['activity_id']}/{token}"
        if pid not in {a.get("problem_id") for a in attempt.get("answers", [])}:
            return {"status": "conflict", "reason": "attempt_disagrees", "problem_id": pid, "evidence": evidence}
    related = re.findall(re.escape(label) + r"-Q0*(\d+)", str(fields_.get("关联") or ""))
    if related:
        evidence["related"] = fields_.get("关联")
        if any(n != number for n in related):
            return {"status": "conflict", "reason": "related_disagrees", "problem_id": pid, "evidence": evidence}
    return {"status": "mapped", "problem_id": pid, "rule": "legacy_source_label", "evidence": evidence}


def legacy_problem_refs(state, activity_id):
    """The rule's result for every question of one exercise activity (read-only list for the learner to confirm)."""
    return {i: legacy_problem_ref(state, i) for i, q in sorted(_objects(state, "question")) if q.get("activity_id") == activity_id}


ENTITY_CONTRACTS = {
    "source": "immutable {course_ids,title,format,content_sha256,source_version,blob_sha256? or content}",
    "page": "immutable {source_id,pdf_page_index,printed_page_label,verified_text,verified_text_sha256,layout_critical?,layout_critical_source?,layout_confirmation?,render_blob_sha256?,blob_refs}",
    "scope": "immutable {activity_id,source_id,page_ids,current_page_id,size_authorization?}",
    "lessonmap": "immutable {activity_id,scope_id,block_ids,page_ids}",
    "preparation": "immutable {activity_id,scope_id,lessonmap_id,receipts}",
    "scan": "immutable {session_id,scope_id,deliveries,evidence_level}",
    "session": "{activity_id,course_id,status,readiness,scope_id?,preparation_id?,scan_id?}",
    "block": "{activity_id,teacher_title,source_role,source_refs:[{page_id,source_excerpt,locator,source_facts?:{title,role,order}}],teaching_arrangement?,body,body_sha256,status,responses,judgments,feelings,deferral?:{gate,coverage_before,teacher:{teacher_id,role},reason?,inferred_state?:{text,by},student,session_id,suspended_question_ids}}",
    "ticket": "{purpose,session_id,activity_id,block_id?,body_sha256?,problem_id?,level?,status,decision}",
    "cursor": "activity ID; {block_id,position,waiting_for (confirmation while a block's one gate is open; old comprehension/feeling/questions read the same),pending_body,next_action,judgement?,evidence_refs,gate?,revisit_return?}",
    "criterion": "immutable {target_kind,target_id,problem_ids,rubric,max_scores,pass_score?}",
    "exercise": "activity ID; {activity_id,course_id,problems,source_order,source_order_status?,source_order_confirmations?,supplemental_ids,teaching_sequence,assistance,attempt_ids,review_ids}",
    "attempt": "immutable {activity_id,exam_id?,answers,student,assistance,hint_gate,closure_skips?:{problem_ids,student}}",
    "question": "{activity_id,problem_id?,text,student,status,answers,problem_ref?:{problem_id,provenance:inferred,rule,evidence,actor}}",
    "review": "immutable {attempt_id,criterion_id,ratings,teacher,supersedes?}",
    "exam_bank": "{course_id,papers,problems,batches,exposures,used_papers,status}; original and official solution source IDs, frozen source/pool metadata",
    "exam_selection": "immutable {bank_id,group_id?,exam_type,cycle,seed,problem_ids,rejected,duration_minutes,scope_snapshot}",
    "exam": "{bank_id,selection_id,activity_id,problem_ids,criterion_id,status,attempt_id?,self_assessment?,flags,reminders,settlement?}",
    "page_head": "source_id/pdf_page_index; {source_id,pdf_page_index,page_id}; current verified page revision",
    "learning_structure": "course ID; {course_id,segments:[{segment_id,title,checkpoint_ids,knowledge_keys}],student_confirmation,plan_reference?}",
    "learning_segment": "course/segment ID; frozen named structure and confirmed checkpoints with completed_at",
    "aged_window": "{course_id,status:candidate|reminder|no_window,completed_segment_ids,eligible_mistake_ids,related_segment_id,used_by?}",
    "aged_calendar": "course ID; {reminded_windows,last_sheet_segment_ids?,last_sheet_at?}; dates do not replace named learning segments",
    "aged_review": "{activity_id,variant_ids,mistake_ids,proposal,status:proposed|authorized,duration_minutes,window_id?}",
    "retest_plan": "{session_ids,course_id,slots,status:pending|paused|complete,results,pending_slots?}; result consumes actual review identity",
    "variant": "{mistake_id,activity_id,problem_id,probe,body,self_solution,judgment_basis,safety,admitted_use:daily|informal_quiz}",
    "exam_reinforcement": "exam ID; {course_id,status:planned|active|complete,required_learning_dates:3,activity_ids?,learning_dates,records}",
}

DOMAIN_DECLARATION = {
    "order": 1,
    "kinds": set(ENTITY_CONTRACTS) | {"ocr_raw", "ocr_correction", "ocr_verification", "mistake"},
    "checks": {
        "routes": {"cursor"},
        "references": {"attempt", "review", "source"},
        "teaching": {"lessonmap", "ocr_correction", "ocr_raw", "ocr_verification", "page", "page_head",
                     "preparation", "scan", "scope", "session", "source"},
        "learning_history": {"attempt", "criterion", "exam", "exam_bank", "exercise", "mistake", "review"},
        "domain_references": {"aged_calendar", "aged_review", "aged_window", "attempt", "block", "criterion", "exam",
                              "exam_bank", "exam_reinforcement", "exam_selection", "learning_segment",
                              "learning_structure", "mistake", "retest_plan", "review", "variant", "exercise",
                              "session", "ticket", "source", "page", "page_head", "scope", "cursor"},
        "authorization": {"block", "session", "ticket"},
        "cloud": {"cursor"},
        "exam_inventory": {"exam_bank", "exam_selection"},
    },
    "check_reads": {"learning_history": {kind: "entity" for kind in ("attempt", "review", "criterion", "exam")}},
}


def _sha(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _problem_id(value, field):
    require(isinstance(value, str) and bool(value.strip()), "INVALID_PROBLEM_ID", f"Use a nonempty string for {field}.")
    return value


def _problem_ids(value, field):
    ids = _list(value, field)
    for index, problem_id in enumerate(ids):
        _problem_id(problem_id, f"{field}[{index}]")
    return ids


def _cursor(state, request, activity_id):
    return _read(state, request, "cursor", activity_id, required=False) or {"block_id": None, "position": "start", "waiting_for": "authorization", "pending_body": None, "next_action": "select_block", "evidence_refs": []}


def _question_marks(state, ids):
    return {i: _question_mark(get(state, "question", i)) for i in ids}


def _source_register(state, request, p):
    fields(p, "source_id", "title", "format", "source_version", "content_sha256")
    _teacher(request); _new(state, "source", p["source_id"])
    require(_sha(p["content_sha256"]), "INVALID_SHA", "Source content SHA-256 is required.")
    require(p["format"] in {"pdf", "epub", "text", "url", "artifact"}, "INVALID_SOURCE_FORMAT", "Unsupported source format.")
    courses = p.get("course_ids", [p.get("course_id")])
    _list(courses, "course_ids")
    require(all(isinstance(x, str) and x for x in courses) and len(courses) == len(set(courses)), "INVALID_COURSES", "Distinct course identities are required.")
    if "content" in p:
        _text(p["content"], "content")
        require(digest(p["content"]) == p["content_sha256"], "SOURCE_HASH_MISMATCH", "Text does not match the declared source hash.")
    else:
        require(p.get("blob_sha256") == p["content_sha256"], "SOURCE_BLOB_REQUIRED", "An immutable source blob or complete text is required.")
    if p["format"] == "pdf":
        require(type(p.get("page_count")) is int and p["page_count"] > 0, "INVALID_PAGE_COUNT", "A PDF needs its physical page count.")
    data = {k: deepcopy(v) for k, v in p.items() if k not in {"source_id", "course_id"}}
    data.update(course_ids=courses, registered_by=deepcopy(request["actor"]))
    effects = [put("source", p["source_id"], data)]
    for cid in courses:
        course = _read(state, request, "course", cid)
        course["source_ids"] = list(dict.fromkeys(course.get("source_ids", []) + [p["source_id"]]))
        effects.append(put("course", cid, course))
    return effects


def _page_register(state, request, p):
    fields(p, "page_id", "source_id", "pdf_page_index", "printed_page_label", "verified_text", "verification")
    _teacher(request); _new(state, "page", p["page_id"])
    source = get(state, "source", p["source_id"])
    require(type(p["pdf_page_index"]) is int and 1 <= p["pdf_page_index"] <= source.get("page_count", 0), "PAGE_OUT_OF_RANGE", "Physical page is outside the source.")
    head_id = f"{p['source_id']}/{p['pdf_page_index']}"
    head = _read(state, request, "page_head", head_id, False)
    previous = [(i, x) for i, x in _objects(state, "page") if x.get("source_id") == p["source_id"] and x.get("pdf_page_index") == p["pdf_page_index"]]
    if previous:
        fields(p, "supersedes_page_id", "correction_reason")
        current = head["page_id"] if head else previous[-1][0]
        require(p["supersedes_page_id"] == current, "PAGE_REVISION_CHANGED", "A correction must name the current immutable page revision.")
        _text(p["correction_reason"], "correction reason")
    else:
        require(not p.get("supersedes_page_id"), "PAGE_PREDECESSOR", "A first page has no predecessor.")
    verification = p["verification"]
    require(isinstance(verification, dict), "INVALID_VERIFICATION", "Verification must identify its evidence.")
    fields(verification, "status", "reference", "source_document_sha256")
    require(verification["status"] == "verified" and verification["source_document_sha256"] == source["content_sha256"], "UNVERIFIED_PAGE", "Page must be verified against this immutable source version.")
    _text(p["verified_text"], "verified_text")
    require("layout_critical" not in p or type(p["layout_critical"]) is bool, "INVALID_LAYOUT_FLAG", "A layout flag is a boolean, never a string or number.")
    require("layout_critical" in p or not ({"layout_critical_source", "layout_confirmation"} & set(p)), "LAYOUT_SOURCE",
            "A layout basis or confirmation belongs with a layout flag; without one the page stays fail-closed.")
    if "layout_critical" in p:
        # DEV13c-4 (B3-07): the flag carries its basis, the C5 machine ratio or a C4 human override.
        basis = p.get("layout_critical_source")
        require(isinstance(basis, str) and (re.fullmatch(r"C5:ratio_[0-9]+(\.[0-9]+)?_thr_[0-9]+(\.[0-9]+)?", basis) is not None
                                            or (basis.startswith("C4:override:") and bool(basis[len("C4:override:"):].strip()))),
                "LAYOUT_SOURCE", "Record the flag's basis: C5:ratio_<r>_thr_<t> from the raster hint, or C4:override:<reason>.")
        machine = re.fullmatch(r"C5:ratio_([0-9.]+)_thr_([0-9.]+)", basis)
        require(not machine or float(machine.group(1)) > float(machine.group(2)), "LAYOUT_SOURCE",
                "A C5 basis supports layout-critical only when its ratio exceeds its threshold.")
        if p["layout_critical"] is False:
            # ◆c: text-only only by a human judgment the learner confirmed after seeing the whole page; the machine hint is a candidate.
            require(basis.startswith("C4:"), "LAYOUT_SOURCE", "A page becomes text-only only by a C4 judgment; the C5 hint is a candidate.")
            confirmation = p.get("layout_confirmation")
            require(isinstance(confirmation, dict), "LAYOUT_CONFIRMATION_REQUIRED",
                    "Show the learner the whole page and record their confirmation that text alone is enough.")
            fields(confirmation, "student", "page_view_reference")
            require(isinstance(confirmation["student"], dict), "STUDENT_DECISION_REQUIRED", "This needs the learner's own confirmation.")
            require_student({**request, "actor": confirmation["student"]})
            _text(confirmation["page_view_reference"], "page view reference")
    data = {k: deepcopy(v) for k, v in p.items() if k != "page_id"}
    data["verified_text_sha256"] = digest(p["verified_text"])
    if "verified_text_sha256" in p:
        require(p["verified_text_sha256"] == data["verified_text_sha256"], "TEXT_HASH_MISMATCH", "Verified text hash differs.")
    render = p.get("render_blob_sha256")
    if render:
        require(_sha(render), "INVALID_SHA", "Invalid render blob hash.")
        fields(p, "render_profile", "pixel_width", "pixel_height", "media_box_points", "ppi", "render_bytes")
        require(type(p["render_bytes"]) is int and p["render_bytes"] >= 0, "INVALID_BLOB_REFERENCE", "Render byte length is required.")
        require(isinstance(p["media_box_points"], list) and len(p["media_box_points"]) == 2, "INVALID_MEDIA_BOX", "MediaBox width and height are required.")
        for val in [p["pixel_width"], p["pixel_height"], p["ppi"], *p["media_box_points"]]: _number(val, "render geometry", 1)
        require(200 <= p["ppi"] <= 600, "PPI_RANGE", "A canonical teaching page requires 200–600 PPI; 300 is the default profile.")
        require(all(abs(px-round(pt/72*p["ppi"])) <= 1 for px, pt in zip([p["pixel_width"], p["pixel_height"]], p["media_box_points"])), "PPI_MISMATCH", "Pixels do not establish the claimed rendering density.")
        data["blob_refs"] = [{"sha256": render, "bytes": p["render_bytes"]}]
    return [put("page", p["page_id"], data), put("page_head", head_id, {"page_id": p["page_id"], "source_id": p["source_id"], "pdf_page_index": p["pdf_page_index"]})]


def validate_current_page(state, page_id):
    """Read-only snapshot validation shared with recovery/readiness consumers."""
    page = get(state, "page", page_id)
    head_id = f"{page['source_id']}/{page['pdf_page_index']}"
    return _page_current(state, {"expected": {key("page_head", head_id): version(state, "page_head", head_id)}}, page_id)


def _ocr(state, request, p, action):
    teacher = _teacher(request)
    if action == "ocr.capture":
        fields(p, "ocr_id", "source_id", "pdf_page_index", "raw_text", "tool", "reference")
        _new(state, "ocr_raw", p["ocr_id"]); source = get(state, "source", p["source_id"])
        require(type(p["pdf_page_index"]) is int and 1 <= p["pdf_page_index"] <= source.get("page_count", 0), "PAGE_OUT_OF_RANGE", "OCR input names a physical source page.")
        require(isinstance(p["raw_text"], str), "INVALID_TEXT", "Preserve OCR output including an empty failed extraction.")
        data = {k: deepcopy(v) for k, v in p.items() if k != "ocr_id"}
        data.update(source_document_sha256=source["content_sha256"], raw_text_sha256=digest(p["raw_text"]), status="unverified", actor=teacher)
        return [put("ocr_raw", p["ocr_id"], data)]
    if action == "ocr.correct":
        fields(p, "correction_id", "ocr_id", "text", "changes", "unresolved")
        _new(state, "ocr_correction", p["correction_id"]); raw = get(state, "ocr_raw", p["ocr_id"])
        _text(p["text"], "corrected text"); _list(p["changes"], "changes", False); _list(p["unresolved"], "unresolved", False)
        if p.get("previous_correction_id"):
            old = get(state, "ocr_correction", p["previous_correction_id"])
            require(old["ocr_id"] == p["ocr_id"], "OCR_CHAIN", "Corrections retain their original raw OCR and page identity.")
        return [put("ocr_correction", p["correction_id"], {**deepcopy(p), "text_sha256": digest(p["text"]), "source_id": raw["source_id"], "pdf_page_index": raw["pdf_page_index"], "status": "unverified", "actor": teacher})]
    if action == "ocr.verify":
        fields(p, "verification_id", "correction_id", "visual_reference", "source_document_sha256", "line_by_line", "key_symbols_checked")
        _new(state, "ocr_verification", p["verification_id"]); corrected = get(state, "ocr_correction", p["correction_id"])
        source = get(state, "source", corrected["source_id"])
        require(not corrected["unresolved"] and p["line_by_line"] is True and p["key_symbols_checked"] is True, "OCR_UNRESOLVED", "Resolve uncertainty and compare lines and key symbols against the original visual source before verification.")
        require(p["source_document_sha256"] == source["content_sha256"], "SOURCE_HASH_MISMATCH", "Verification is bound to the original source bytes.")
        _text(p["visual_reference"], "original visual reference")
        return [put("ocr_verification", p["verification_id"], {**deepcopy(p), "text_sha256": corrected["text_sha256"], "status": "verified", "actor": teacher, "evidence_level": "attributed_visual_comparison"})]
    fields(p, "page_id", "verification_id", "printed_page_label")
    verified = get(state, "ocr_verification", p["verification_id"]); corrected = get(state, "ocr_correction", verified["correction_id"])
    page = {k: deepcopy(v) for k, v in p.items() if k != "verification_id"}
    page.update(source_id=corrected["source_id"], pdf_page_index=corrected["pdf_page_index"], verified_text=corrected["text"], ocr_id=corrected["ocr_id"], correction_id=verified["correction_id"], ocr_verification_id=p["verification_id"], verification={"status": "verified", "reference": verified["visual_reference"], "source_document_sha256": verified["source_document_sha256"]})
    return _page_register(state, request, page)


def _scope_create(state, request, p):
    fields(p, "scope_id", "activity_id", "source_id", "page_ids", "current_page_id")
    _teacher(request); _new(state, "scope", p["scope_id"])
    activity, course = _course_activity(state, request, p["activity_id"])
    source = get(state, "source", p["source_id"])
    require(activity["course_id"] in source["course_ids"], "SOURCE_COURSE_MISMATCH", "Source does not belong to this course.")
    pages = _list(p["page_ids"], "page_ids")
    require(len(pages) == len(set(pages)) and p["current_page_id"] in pages, "INVALID_SCOPE", "Scope must contain distinct pages and its current page.")
    assets = [_page_current(state, request, i) for i in pages]
    require(all(a["source_id"] == p["source_id"] for a in assets), "SOURCE_IDENTITY_MISMATCH", "Mixed source versions in Scope.")
    indices = [a["pdf_page_index"] for a in assets]
    require(indices == list(range(indices[0], indices[0]+len(indices))), "NONCONTIGUOUS_SCOPE", "Scope must be physically ordered and continuous.")
    total = source["page_count"]
    require(type(total) is int and total > 0, "SOURCE_PENDING", "Resolve the source's physical page count before preparing a scope.")
    data = {k: deepcopy(p[k]) for k in ("activity_id", "source_id", "page_ids", "current_page_id")}
    if total >= 5 and len(pages) > 8:
        # DEV13c-4 ◆a (B3-11): a larger window needs the learner's own decision for this Scope version; no upper limit.
        authorization = p.get("size_authorization")
        require(isinstance(authorization, dict), "SCOPE_SIZE",
                "Scope is five to eight pages; a larger window needs the learner's own decision (size_authorization), told that every new session rereads the whole Scope.")
        require(isinstance(authorization.get("student"), dict), "STUDENT_DECISION_REQUIRED", "A larger window needs the learner's own decision.")
        require_student({**request, "actor": authorization["student"]})
        data["size_authorization"] = {"student": deepcopy(authorization["student"]), "pages": len(pages)}
    else:
        require((total < 5 and indices == list(range(1, total+1))) or (total >= 5 and 5 <= len(pages) <= 8), "SCOPE_SIZE", "Scope is five to eight pages, or all pages of a short source.")
    return [put("scope", p["scope_id"], data)]


def _source_facts(ref, page):
    """Validate optional explicit source metadata; never infer it from teaching prose."""
    if "source_facts" not in ref:
        return
    facts = ref["source_facts"]
    require(isinstance(facts, dict) and set(facts) == {"title", "role", "order"},
            "SOURCE_FACTS", "Source facts name the original title (null if untitled), role and order within this page.")
    title = facts["title"]
    require(title is None or (isinstance(title, str) and bool(title.strip()) and title in page["verified_text"]),
            "SOURCE_TITLE", "An original title must occur in the verified page; teacher titles stay separate.")
    require(facts["role"] in {"definition", "theorem", "proof", "example", "exercise", "explanation", "summary", "background"},
            "SOURCE_FACTS_ROLE", "Use the original source role, not a teacher-generated title or classification.")
    require(type(facts["order"]) is int and facts["order"] > 0, "SOURCE_FACTS_ORDER", "Declare a positive original order within this source page; it is not the teaching order.")


def _block_create(state, request, p):
    fields(p, "block_id", "activity_id", "teacher_title", "source_role", "body")
    opt_in = _student_choice(request, {"请加练", "加练", "我想加练", "request supplement", "extra practice"}) if p["source_role"] == "teacher_generated" else None
    if opt_in is None: _teacher(request)
    _new(state, "block", p["block_id"])
    activity, course = _course_activity(state, request, p["activity_id"])
    _text(p["teacher_title"], "teacher_title"); _text(p["body"], "body")
    require(p["source_role"] in {"definition", "theorem", "proof", "example", "exercise", "explanation", "summary", "background", "teacher_generated"}, "INVALID_SOURCE_ROLE", "Source role is separate from the teacher's chosen title.")
    refs = p.get("source_refs", [])
    _list(refs, "source_refs", nonempty=_textbook(course, activity) and opt_in is None)
    for ref in refs:
        fields(ref, "page_id", "source_excerpt", "locator")
        page = _page_current(state, request, ref["page_id"])
        source = get(state, "source", page["source_id"])
        require(source.get("purpose") not in {"exam_paper", "exam_solution"}, "ASSESSMENT_ISOLATION", "Examination sources do not enter teaching blocks; admitted practice questions use the exercise bank route.")
        require(activity["course_id"] in source["course_ids"], "SOURCE_COURSE_MISMATCH", "Block uses a different course's source.")
        _text(ref["source_excerpt"], "source_excerpt")
        require(ref["source_excerpt"] in page["verified_text"], "EXCERPT_MISMATCH", "The source excerpt must occur verbatim in the verified page text.")
        _text(ref["locator"], "source locator")
        _source_facts(ref, page)
    source_roles = {ref["source_facts"]["role"] for ref in refs if "source_facts" in ref}
    if refs and len(source_roles) == 1 and all("source_facts" in ref for ref in refs) and opt_in is None:
        require(p["source_role"] in source_roles, "SOURCE_ROLE_CONFLICT", "The block's source role contradicts its explicit original source facts; put the teacher's arrangement in teaching_arrangement.")
    data = {"activity_id": p["activity_id"], "teacher_title": p["teacher_title"], "source_role": p["source_role"], "source_refs": deepcopy(refs), "body": p["body"], "body_sha256": digest(p["body"]), "status": "planned", "responses": [], "judgments": [], "feelings": [], "coverage": "uncovered"}
    data["body_role"] = "teaching_explanation"
    if "teaching_arrangement" in p:
        arrangement = p["teaching_arrangement"]
        require(isinstance(arrangement, dict) and set(arrangement) == {"kind", "reason"}, "TEACHING_ARRANGEMENT", "Describe the teaching arrangement separately from the source facts.")
        require(arrangement["kind"] in {"original", "split", "merge", "forward_reference"}, "TEACHING_ARRANGEMENT", "Use original, split, merge or a brief forward reference; actual sequence belongs to the LessonMap.")
        _text(arrangement["reason"], "teaching arrangement reason")
        data["teaching_arrangement"] = deepcopy(arrangement)
        contextual_roles = {"background", "explanation", "summary"}
        if (arrangement["kind"] == "forward_reference" and p["source_role"] in contextual_roles
                and refs and all("source_facts" in ref for ref in refs) and source_roles <= contextual_roles):
            # A mention of future work is retained source context, not a new
            # comprehension obligation. Definitions, proofs and problems retain
            # their obligation even when previewed. This records an attributed
            # classification; it does not establish understanding or consent.
            data["coverage"] = "outside_active_lesson_boundary"
            data["coverage_basis"] = {"kind": "forward_reference", "reason": arrangement["reason"], "teacher": deepcopy(request["actor"])}
    data["source_facts_status"] = "attributed" if refs and all("source_facts" in ref for ref in refs) else "not_recorded"
    if opt_in is not None: data["opt_in"] = opt_in
    return [put("block", p["block_id"], data)]


SUPPLEMENT_SPLIT_WARN_CHARS = 1200


class PlannedEffects(list):
    """Effects list carrying non-blocking planner warnings without changing Journal serialization."""

    def __init__(self, iterable=(), *, warnings=()):
        super().__init__(iterable)
        self.warnings = list(warnings)

    def __deepcopy__(self, memo):
        return [deepcopy(item, memo) for item in self]


def supplement_warnings(payload_or_body) -> list[dict]:
    body = payload_or_body.get("body", "") if isinstance(payload_or_body, dict) else (payload_or_body or "")
    if not isinstance(body, str):
        return []
    chars = len(body)
    multi_step_proof = chars >= 600 and bool(
        re.search(r"(?im)(?:^#{1,4}\s*(?:证明|完整证明|例题|Proof|Worked\s+Example)|证毕|Q\.E\.D\.|∎)", body)
        and re.search(r"(?im)(?:第一步|第二步|Step\s*1|Step\s*2|\(\s*1\s*\).*\(\s*2\s*\))", body, re.S)
    )
    if chars >= SUPPLEMENT_SPLIT_WARN_CHARS or multi_step_proof:
        return [{
            "code": "SUPPLEMENT_TOO_LONG_SPLIT_RECOMMENDED",
            "action": "block.supplement.record",
            "body_chars": chars,
            "threshold_chars": SUPPLEMENT_SPLIT_WARN_CHARS,
            "message": (
                "Supplement body is overly long or dumps a multi-step proof/example; "
                "use lesson.prepare_next to split dedicated teaching blocks instead."
            ),
        }]
    return []


def _block_supplement(state, request, p):
    fields(p, "block_id", "body_sha256", "supplement_id", "body", "reason")
    _teacher(request)
    block = _read(state, request, "block", p["block_id"])
    _course_activity(state, request, block["activity_id"])
    require(block.get("presented_in") or block.get("status") in {"presented", "understood", "feeling_recorded"},
            "BLOCK_NOT_PRESENTED", "Prepare the complete initial explanation in block.body; supplements extend an already presented block.")
    require(block["body_sha256"] == p["body_sha256"], "BODY_CHANGED", "The supplement must identify the original authorized body.")
    _text(p["body"], "supplement body"); _text(p["reason"], "supplement reason")
    supplements = block.setdefault("supplements", [])
    require(not any(x["id"] == p["supplement_id"] for x in supplements), "SUPPLEMENT_EXISTS", "Supplement identities cannot be reused.")
    item = {"id": p["supplement_id"], "body": p["body"], "body_sha256": digest(p["body"]),
            "original_body_sha256": block["body_sha256"], "role": "supplement", "reason": p["reason"],
            "recorded_revision": state["revision"] + 1, "actor": deepcopy(request["actor"])}
    if p.get("source_note_id"):
        note = _read(state, request, "study_note", p["source_note_id"])
        require(note.get("activity_id") == block["activity_id"] and note.get("body") == p["body"],
                "SUPPLEMENT_NOTE_MISMATCH", "An attached note must be the exact saved body of this activity.")
        item["source_note"] = {"id": p["source_note_id"], "version": version(state, "study_note", p["source_note_id"])}
    discussion = episode_evidence.discussion_source(state, request, p)
    if discussion is not None:
        item["source_discussion_ref"] = discussion
    supplements.append(item)
    warnings = supplement_warnings(p)
    effects = [put("block", p["block_id"], block)]
    return PlannedEffects(effects, warnings=warnings) if warnings else effects


def _cloud_anchor_resolve(state, request, p):
    fields(p, "session_id", "event_id", "event_sha256", "mapping_evidence")
    _teacher(request); _text(p["mapping_evidence"], "mapping evidence")
    session, activity, course = _context(state, request, p["session_id"], allow_pending_cloud=True)
    aid = session["activity_id"]
    cursor = _cursor(state, request, aid)
    anchor = cursor.get("cloud_anchor", {})
    require(anchor.get("status") == "pending_mapping" and anchor.get("event_id") == p["event_id"]
            and anchor.get("event_sha256") == p["event_sha256"]
            and anchor.get("target") == {"course_id": activity["course_id"], "activity_id": aid},
            "CLOUD_ANCHOR_IDENTITY", "Resolve the exact pending cloud event on its own activity.")
    event = _read(state, request, "cloud_event", p["event_id"])
    application = event.get("application", {})
    require(event.get("status") in {"applied", "synced"}
            and event.get("course_id") == activity["course_id"] and event.get("activity_id") == aid
            and event.get("block", {}).get("sha256") == p["event_sha256"]
            and application.get("mode") == "progress"
            and application.get("target") == anchor.get("target")
            and application.get("request_id") == anchor.get("application_request_id"),
            "CLOUD_ANCHOR_EVIDENCE", "The anchor must match the actual applied progress event, body and target.")
    mapping = {"session_id": p["session_id"], "evidence": p["mapping_evidence"],
               "actor": deepcopy(request["actor"]), "revision": state["revision"] + 1}
    if activity["activity_type"] == "exercise":
        fields(p, "problem_id", "problem_sha256")
        exercise = _read(state, request, "exercise", aid)
        problem = exercise.get("problems", {}).get(p["problem_id"])
        require(problem is not None and digest(problem["text"]) == p["problem_sha256"],
                "CLOUD_MAPPING_PROBLEM", "Map an exact problem in the target exercise.")
        if problem.get("page_id"):
            page = _page_current(state, request, problem["page_id"])
            fields(p, "source_delivery")
            delivery = p["source_delivery"]
            fields(delivery, "page_id", "session_id", "host_reference", "form", "source_document_sha256")
            source = get(state, "source", page["source_id"])
            require(delivery["page_id"] == problem["page_id"] and delivery["session_id"] == p["session_id"]
                    and delivery["source_document_sha256"] == source["content_sha256"],
                    "SCAN_IDENTITY", "Exercise mapping requires the current source and session.")
            if delivery["form"] == "verified_text":
                require(page.get("layout_critical") is False and delivery.get("content") == page["verified_text"],
                        "SCAN_CONTENT", "Read the complete verified exercise page.")
            elif delivery["form"] == "render_png":
                require(page.get("render_blob_sha256") and delivery.get("blob_sha256") == page["render_blob_sha256"]
                        and delivery.get("whole_page") is True, "SCAN_RENDER", "Read the complete current page render.")
            else:
                require(delivery["form"] == "pdf_direct" and delivery.get("whole_page") is True,
                        "SCAN_FORM", "Use an actual whole-page delivery.")
            mapping["source_delivery"] = deepcopy(delivery)
        mapping.update(problem_id=p["problem_id"], problem_sha256=p["problem_sha256"])
    else:
        fields(p, "block_id", "body_sha256")
        block = _read(state, request, "block", p["block_id"])
        require(block["activity_id"] == aid and block["body_sha256"] == p["body_sha256"],
                "CLOUD_MAPPING_BLOCK", "Map an exact block in the target activity.")
        if _textbook(course, activity):
            prep = get(state, "preparation", session["preparation_id"])
            lessonmap = get(state, "lessonmap", prep["lessonmap_id"])
            require(p["block_id"] in lessonmap["block_ids"], "BLOCK_OUTSIDE_SCOPE", "The mapped block belongs to the current prepared Scope.")
        if cursor.get("waiting_for") in OPEN_GATES:
            require(cursor.get("block_id") == p["block_id"], "PREVIOUS_GATE_OPEN", "Resolve the position without replacing the unfinished local block.")
        else:
            require(cursor.get("waiting_for") in {None, "authorization", "ready", "start"},
                    "CLOUD_MAPPING_GATE", "Keep an unresolved local gate for explicit recovery.")
            require(block.get("status") == "planned" or cursor.get("block_id") == p["block_id"],
                    "BLOCK_NOT_AVAILABLE", "An advanced position maps to an available block, not invented coverage.")
            cursor.update(waiting_for="authorization", next_action="authorize_mapped_block")
        mapping.update(block_id=p["block_id"], body_sha256=p["body_sha256"])
    anchor.update(status="resolved", requires_current_session_revalidation=False, mapping=mapping)
    cursor["cloud_anchor"] = anchor
    cursor["requires_current_session_revalidation"] = False
    return [put("cursor", aid, cursor)]


def _map_create(state, request, p):
    if "route_items" in p:
        from .lesson_segments import map_create
        return map_create(state, request, p)
    fields(p, "lessonmap_id", "activity_id", "scope_id", "block_ids")
    _teacher(request); _new(state, "lessonmap", p["lessonmap_id"])
    scope = get(state, "scope", p["scope_id"])
    require(scope["activity_id"] == p["activity_id"], "SCOPE_ACTIVITY_MISMATCH", "Scope belongs to another activity.")
    ids = _list(p["block_ids"], "block_ids")
    require(len(ids) == len(set(ids)), "DUPLICATE_BLOCK", "Map blocks must be distinct.")
    pages = set(); original_positions = []
    for bid in ids:
        block = _read(state, request, "block", bid)
        require(block["activity_id"] == p["activity_id"], "BLOCK_ACTIVITY_MISMATCH", "Map includes another activity's block.")
        pages.update(r["page_id"] for r in block["source_refs"])
        positions = [(get(state, "page", r["page_id"])["pdf_page_index"], r["source_facts"]["order"])
                     for r in block["source_refs"] if "source_facts" in r]
        if positions and len(positions) == len(block["source_refs"]): original_positions.append(min(positions))
    require(pages == set(scope["page_ids"]), "MAP_COVERAGE", "LessonMap must cover exactly the whole Scope.")
    if len(original_positions) == len(ids) and original_positions != sorted(original_positions):
        fields(p, "sequence_rationale")
    data = {"activity_id": p["activity_id"], "scope_id": p["scope_id"], "block_ids": deepcopy(ids), "page_ids": deepcopy(scope["page_ids"])}
    if "sequence_rationale" in p:
        data["sequence_rationale"] = _text(p["sequence_rationale"], "teaching sequence rationale")
    return [put("lessonmap", p["lessonmap_id"], data)]


def validate_edition_check(page, receipt, source_document_sha256):
    """Compare attributed observations of current canonical text and whole-page image.

    This is structured evidence validation, not OCR or proof of visual inspection.
    Source and text hashes are checked by the enclosing preparation validator.
    """
    require(isinstance(receipt, dict) and receipt.get("verified_text_sha256") == page.get("verified_text_sha256")
            and receipt.get("source_document_sha256") == source_document_sha256, "RECEIPT_IDENTITY",
            "Receipt hashes do not bind the canonical content.")
    if not page.get("render_blob_sha256") or not page.get("verified_text"):
        return {"ok": True, "checked": False, "evidence_level": "attributed_observations"}
    check = receipt.get("edition_check")
    require(isinstance(check, dict), "EDITION_CHECK_REQUIRED",
            "Compare the canonical text with the stored whole-page PNG before preparing this page.")
    require(check.get("render_blob_sha256") == page["render_blob_sha256"], "EDITION_CHECK_RENDER",
            "Edition comparison must name this page's current stored PNG hash.")
    require(check.get("whole_page") is True and isinstance(check.get("visual_reference"), str)
            and bool(check["visual_reference"].strip()), "EDITION_CHECK_INVALID",
            "Attribute the actual full-page image observation with a visual_reference and whole_page:true.")
    observations = []
    for name in ("text", "image"):
        observed = check.get(name)
        require(isinstance(observed, dict) and set(observed) == {"title", "example_markers", "theorem_markers"},
                "EDITION_CHECK_INVALID", "Record separate text and image title, example_markers and theorem_markers.")
        require(isinstance(observed["title"], str) and observed["title"] == observed["title"].strip(),
                "EDITION_CHECK_INVALID", "Use the observed title, or an empty string on a continuation page.")
        for name in ("example_markers", "theorem_markers"):
            markers = observed[name]
            require(isinstance(markers, list) and all(isinstance(x, str) and bool(x.strip()) and x == x.strip() for x in markers),
                    "EDITION_CHECK_INVALID", "Markers must be ordered nonempty strings; use [] if none occur.")
        observations.append(observed)
    require(observations[0] == observations[1], "EDITION_CHECK_CONTENT",
            "The independently observed page title and ordered markers disagree; correct the page before preparing.")
    observed = observations[0]
    require(observed["title"] in page["verified_text"], "EDITION_CHECK_CONTENT",
            "The observed title must occur in the canonical verified text.")
    for name in ("example_markers", "theorem_markers"):
        offset = 0
        for marker in observed[name]:
            position = page["verified_text"].find(marker, offset)
            require(position >= 0, "EDITION_CHECK_CONTENT", "Observed markers must occur in canonical text in their stated order.")
            offset = position + len(marker)
    return {"ok": True, "checked": True, "evidence_level": "attributed_observations"}


def _prepare(state, request, p, *, reuse_receipts=False):
    fields(p, "preparation_id", "activity_id", "scope_id", "lessonmap_id", "receipts")
    _teacher(request); _new(state, "preparation", p["preparation_id"])
    activity, course = _course_activity(state, request, p["activity_id"])
    scope = get(state, "scope", p["scope_id"]); lm = get(state, "lessonmap", p["lessonmap_id"])
    require(scope["activity_id"] == lm["activity_id"] == p["activity_id"] and lm["scope_id"] == p["scope_id"], "PREPARATION_IDENTITY", "Scope, map and activity must match.")
    receipts = _list(p["receipts"], "receipts")
    require(len(receipts) == len(scope["page_ids"]) and {r.get("page_id") for r in receipts} == set(scope["page_ids"]), "RECEIPT_COVERAGE", "One preparation receipt is required for every Scope page.")
    for receipt in receipts:
        fields(receipt, "page_id", "reference", "verified_text_sha256", "source_document_sha256")
        page = _page_current(state, request, receipt["page_id"]); source = get(state, "source", page["source_id"])
        if reuse_receipts:
            require(receipt["verified_text_sha256"] == page["verified_text_sha256"] and receipt["source_document_sha256"] == source["content_sha256"], "RECEIPT_IDENTITY", "Receipt hashes do not bind the canonical content.")
        else:
            validate_edition_check(page, receipt, source["content_sha256"])
    from .lesson_segments import validate_replacement
    validate_replacement(state, request, activity, lm)
    old_scope = activity.get("scope_id")
    if old_scope and old_scope != p["scope_id"]:
        old_prep = get(state, "preparation", activity["preparation_id"])
        old_map = get(state, "lessonmap", old_prep["lessonmap_id"])
        for bid in set(old_map["block_ids"]) - set(lm["block_ids"]):
            block = _read(state, request, "block", bid)
            from .lesson_segments import source_replacement
            require(source_replacement(lm, bid) or block.get("coverage") in {"covered", "explicitly_deferred", "outside_active_lesson_boundary"}, "UNCLOSED_SCOPE_BLOCK", "An unfinished block cannot silently leave Scope.")
    data = {k: deepcopy(p[k]) for k in ("activity_id", "scope_id", "lessonmap_id", "receipts")}
    data["prepared_by"] = deepcopy(request["actor"])
    activity.update(scope_id=p["scope_id"], preparation_id=p["preparation_id"])
    return [put("preparation", p["preparation_id"], data), put("activity", p["activity_id"], activity)]


def _lesson_prepare_next(state, request, p):
    """Prepare one new block inside this session's unchanged, already read Scope."""
    if "route_item_id" in p or "route_items" in p:
        from .lesson_segments import prepare_next
        return prepare_next(state, request, p)
    names = {"session_id", "lessonmap_id", "preparation_id", "after_block_id", "reason", "block", "criterion"}
    fields(p, *sorted(names))
    require(set(p) == names, "CONTINUATION_FIELDS", "Use the current session's activity, Scope and receipts; this action only adds one inline block and criterion.")
    _teacher(request)
    session, activity, course = _context(state, request, p["session_id"])
    require(_textbook(course, activity), "TEXTBOOK_LESSON_REQUIRED", "Same-Scope continuation applies to an active textbook Mastery lesson.")
    require(not any(t.get("session_id") == p["session_id"] and t.get("purpose") == "next_block"
                    and t.get("status") == "issued" for _, t in _objects(state, "ticket")),
            "TICKET_ALREADY_ISSUED", "Resolve the existing next-block permission before preparing another block; it is not reused or silently revoked.")
    _text(p["reason"], "continuation reason")
    scope = get(state, "scope", session["scope_id"])
    previous = get(state, "preparation", session["preparation_id"])
    old_map = get(state, "lessonmap", previous["lessonmap_id"])
    activity_id = session["activity_id"]
    require(scope["activity_id"] == previous["activity_id"] == old_map["activity_id"] == activity_id
            and previous["scope_id"] == old_map["scope_id"] == session["scope_id"],
            "PREPARATION_IDENTITY", "The existing preparation and map must belong to the current session's exact Scope.")
    require(p["after_block_id"] in old_map["block_ids"], "CONTINUATION_ANCHOR", "Insert after one named block of the current map without dropping or reordering its blocks.")
    block = p["block"]; criterion = p["criterion"]
    block_fields = {"block_id", "teacher_title", "source_role", "source_refs", "body", "teaching_arrangement"}
    require(isinstance(block, dict) and set(block) <= block_fields,
            "CONTINUATION_BLOCK", "Provide a new inline block; its activity is the session's activity.")
    fields(block, "block_id", "teacher_title", "source_role", "source_refs", "body")
    require(block["source_role"] != "teacher_generated", "SUPPLEMENT_OPT_IN_REQUIRED", "Use the explicit learner opt-in route for teacher-generated extra practice.")
    refs = _list(block["source_refs"], "source_refs")
    require(all(isinstance(ref, dict) and ref.get("page_id") in scope["page_ids"] for ref in refs),
            "BLOCK_OUTSIDE_SCOPE", "The added block can only use pages already in the current, consumed Scope.")
    require(isinstance(criterion, dict) and set(criterion) == {"criterion_id", "rubric"},
            "CONTINUATION_CRITERION", "Provide one new criterion_id and rubric; its block target is bound by this action.")

    # Compose existing validators against an in-memory plan. New objects receive
    # local version preconditions; every dependency that existed before this
    # request still uses the caller's original version. No partial plan is saved.
    working = {**state, "objects": dict(state["objects"])}
    local_request = {**request, "expected": dict(request.get("expected", {}))}
    effects = {}

    def stage(rows):
        for effect in rows:
            name = key(effect["kind"], effect["id"])
            existing = state["objects"].get(name)
            staged_version = existing["version"] if existing else state["revision"]
            working["objects"][name] = {"kind": effect["kind"], "id": effect["id"],
                                        "version": staged_version, "data": deepcopy(effect["data"])}
            if existing is None:
                local_request["expected"][name] = staged_version
            effects[name] = effect

    stage(_block_create(working, local_request, {**block, "activity_id": activity_id}))
    stage(_criterion_create(working, local_request, {**criterion, "target_kind": "block", "target_id": block["block_id"]}))
    ids = list(old_map["block_ids"])
    ids.insert(ids.index(p["after_block_id"]) + 1, block["block_id"])
    stage(_map_create(working, local_request, {"lessonmap_id": p["lessonmap_id"], "activity_id": activity_id,
          "scope_id": session["scope_id"], "block_ids": ids, "sequence_rationale": p["reason"]}))
    rows = _prepare(working, local_request, {"preparation_id": p["preparation_id"], "activity_id": activity_id,
                    "scope_id": session["scope_id"], "lessonmap_id": p["lessonmap_id"], "receipts": deepcopy(previous["receipts"])}, reuse_receipts=True)
    rows[0]["data"]["continuation"] = {"session_id": p["session_id"], "previous_preparation_id": session["preparation_id"],
        "previous_lessonmap_id": previous["lessonmap_id"], "added_block_id": block["block_id"],
        "after_block_id": p["after_block_id"], "reason": p["reason"]}
    stage(rows)
    session["preparation_id"] = p["preparation_id"]
    stage([put("session", p["session_id"], session)])
    return list(effects.values())


def _class_binding(state, request, session_id, session, previous_id, handled=None):
    """Bind a technical transition to the learner-attributed actual class."""
    decision = require_student(request)
    require(previous_id != session_id, "CLASS_IDENTITY", "Name a previous technical session.")
    previous = _read(state, request, "session", previous_id)
    require(previous["activity_id"] == session["activity_id"], "CLASS_IDENTITY", "A continuation stays in the same activity.")
    anchor = _class_anchor(previous_id, previous)
    require(anchor != session_id, "CLASS_IDENTITY", "A continuation cannot point back to itself.")
    root = previous if anchor == previous_id else _read(state, request, "session", anchor)
    require(root["activity_id"] == session["activity_id"], "CLASS_IDENTITY", "The class anchor belongs to this activity.")
    require(not session.get("class_session_id") or session["class_session_id"] == anchor, "CLASS_ALREADY_BOUND", "Retain the existing actual class binding.")
    session.update(class_session_id=anchor, class_continuation={"previous_session_id": previous_id, "decision": decision})
    if handled is not None:
        require(isinstance(handled, dict), "CLASS_CHECK_EVIDENCE", "A historical check handling needs its actual statement and evidence.")
        fields(handled, "statement", "evidence_reference")
        require_student(request, exact_text=handled["statement"])
        session["prior_check_handled"] = {**deepcopy(handled), "class_session_id": anchor, "decision": decision,
                                          "completes_plan": False, "creates_results": False}
    elif previous.get("prior_check_handled"):
        session["prior_check_handled"] = deepcopy(previous["prior_check_handled"])
    return session


def _session_class_bind(state, request, p):
    fields(p, "session_id", "previous_session_id")
    session = _read(state, request, "session", p["session_id"])
    require(session.get("status") == "active", "SESSION_CLOSED", "Bind the active technical session.")
    session = _class_binding(state, request, p["session_id"], session, p["previous_session_id"], p.get("prior_check_handled"))
    return [put("session", p["session_id"], session)]


def _session_start(state, request, p):
    fields(p, "session_id", "activity_id")
    _new(state, "session", p["session_id"])
    activity, course = _course_activity(state, request, p["activity_id"])
    require(course.get("status") == "ongoing" and not course.get("paused") and not course.get("retired"), "COURSE_NOT_ONGOING", "Resume the course explicitly before starting teaching.")
    require(activity["status"] == "ongoing", "ACTIVITY_NOT_ONGOING", "Start the activity before starting a session.")
    require(not any(s.get("activity_id") == p["activity_id"] and s.get("status") == "active" for _, s in _objects(state, "session")), "ACTIVE_SESSION", "Close the previous session before starting a fresh one.")
    data = {"activity_id": p["activity_id"], "course_id": activity["course_id"], "status": "active", "readiness": "ready", "opening_presented": False}
    if "teaching_mode" in p:
        data["teaching_mode"] = episode_evidence.teaching_mode(p["teaching_mode"])
    if p.get("started_at") is not None:
        # DEV13c-5 #4: the actual start fixes the session's learning day, in the learner's zone and cutoff.
        data.update(started_at=p["started_at"], learning_day=student_learning_day(state, _timestamp(p["started_at"])))
    if _textbook(course, activity):
        fields(activity, "preparation_id", "scope_id")
        prep = get(state, "preparation", activity["preparation_id"])
        require(prep["scope_id"] == activity["scope_id"] and prep["activity_id"] == p["activity_id"], "PREPARATION_IDENTITY", "The current preparation does not match this activity.")
        data.update(readiness="source_pending", preparation_id=activity["preparation_id"], scope_id=activity["scope_id"])
    if p.get("continues_session_id"):
        data = _class_binding(state, request, p["session_id"], data, p["continues_session_id"])
    if p.get('same_class_as'):
        require(episode_evidence.rules10() and not p.get('continues_session_id'), 'CLASS_IDENTITY',
                'A cross-activity transition is separate from same-activity continuation.')
        previous = _read(state, request, 'session', p['same_class_as'])
        require(previous.get('status') == 'closed' and previous.get('course_id') == data['course_id']
                and previous['activity_id'] != data['activity_id'], 'CLASS_IDENTITY',
                'Identify the preceding closed segment of this actual class in the same course.')
        data.update(same_class_as=previous.get('same_class_as') or _class_anchor(p['same_class_as'], previous),
                    previous_segment=p['same_class_as'], transition_decision=require_student(request))
    cursor = _cursor(state, request, p["activity_id"])
    cursor["next_action"] = "present_opening" if not activity.get("opening_confirmed") else cursor.get("next_action", "select_block")
    extra = []
    if p.get("retest_plan_id"):
        extra = retests.claim_pending(state, request, session_id=p["session_id"], session=data)
    return [put("session", p["session_id"], data), put("cursor", p["activity_id"], cursor)] + extra


def _scan_record(state, request, p):
    fields(p, "scan_id", "session_id", "scope_id", "deliveries")
    _teacher(request); _new(state, "scan", p["scan_id"])
    session, activity, course = _context(state, request, p["session_id"], ready=False)
    require(session.get("scope_id") == activity.get("scope_id") == p["scope_id"], "SCAN_SCOPE_MISMATCH", "This delivery must bind the current session's Scope.")
    scope = get(state, "scope", p["scope_id"])
    deliveries = _list(p["deliveries"], "deliveries")
    consumed_sources = {}
    require({x.get("page_id") for x in deliveries} == set(scope["page_ids"]), "SCAN_COVERAGE", "Delivery must cover the complete Scope, without extra pages.")
    for delivery in deliveries:
        fields(delivery, "page_id", "form", "host_reference", "session_id", "source_document_sha256", "printed_page_label")
        require(delivery["session_id"] == p["session_id"], "SCAN_SESSION_MISMATCH", "A delivery from a previous conversation is not current evidence.")
        page = _page_current(state, request, delivery["page_id"]); source = get(state, "source", page["source_id"])
        if source.get("blob_sha256"):
            consumed_sources[page["source_id"]] = {"source_id": page["source_id"], "blob_sha256": source["blob_sha256"]}
        require(delivery["source_document_sha256"] == source["content_sha256"] and str(delivery["printed_page_label"]) == str(page["printed_page_label"]), "SCAN_IDENTITY", "Source version or printed page label differs.")
        if delivery["form"] == "verified_text":
            require(page.get("layout_critical") is False, "RENDER_REQUIRED", "Layout critical or unknown pages require full-page rendering.")
            require(delivery.get("content") == page["verified_text"], "SCAN_CONTENT", "Metadata or a summary is not the whole verified page body.")
        elif delivery["form"] == "render_png":
            require(page.get("render_blob_sha256") and delivery.get("blob_sha256") == page["render_blob_sha256"], "SCAN_RENDER", "The delivered image must match the complete page render.")
            require(delivery.get("whole_page") is True, "SCAN_CONTENT", "A crop is not a whole-page delivery.")
        elif delivery["form"] == "pdf_direct":
            require(delivery.get("whole_page") is True, "SCAN_CONTENT", "A direct PDF delivery must show the whole page.")
        else:
            raise DomainError("SCAN_FORM", "Unrecognized source-delivery form.")
    data = {k: deepcopy(p[k]) for k in ("session_id", "scope_id", "deliveries")}
    data["consumed_sources"] = list(consumed_sources.values())
    data.update(evidence_level="attributed_host_delivery", duplicate_page_count=len(deliveries)-len(scope["page_ids"]), pdf_direct_is_weaker_proxy=any(x["form"] == "pdf_direct" for x in deliveries))
    session.update(readiness="ready", scan_id=p["scan_id"])
    return [put("scan", p["scan_id"], data), put("session", p["session_id"], session)]


def _validate_skeleton(value):
    fields(value, "selected_route", "origins")
    public = {"selected_route", "rationale", "origins", "deferred"}
    private = {"knobs", "if_shifted", "teacher_notes"}
    require(value.keys() <= public | private, "INVALID_PAYLOAD", "Unknown lesson skeleton field.")
    _text(value["selected_route"], "selected_route")
    for origin in _list(value["origins"], "origins"):
        fields(origin, "source", "detail")
        require(origin.keys() <= {"source", "detail"}, "INVALID_PAYLOAD", "Use only source and detail for a public origin.")
        _text(origin["source"], "source")
        _text(origin["detail"], "detail")
    for row in _list(value.get("deferred", []), "deferred", nonempty=False):
        fields(row, "item")
        require(row.keys() <= {"item", "reason", "revisit_when"}, "INVALID_PAYLOAD", "Unknown deferred field.")
        _text(row["item"], "item")
        for name in ("reason", "revisit_when"):
            require(isinstance(row.get(name, ""), str), "INVALID_TEXT", f"Text required: {name}")
    for name in ("rationale", "teacher_notes"):
        require(isinstance(value.get(name, ""), str), "INVALID_TEXT", f"Text required: {name}")
    require(isinstance(value.get("knobs", {}), dict), "INVALID_PAYLOAD", "knobs must be an object.")
    require(isinstance(value.get("if_shifted", {}), (dict, list)), "INVALID_PAYLOAD", "if_shifted requires an object or list.")


def _opening(state, request, p):
    fields(p, "session_id", "overview", "knowledge_tree")
    _teacher(request); session, activity, course = _context(state, request, p["session_id"])
    _text(p["overview"], "overview"); _text(p["knowledge_tree"], "knowledge_tree")
    opening = {"overview": p["overview"], "knowledge_tree": p["knowledge_tree"]}
    if "skeleton" in p:
        _validate_skeleton(p["skeleton"])
        skeleton = deepcopy(p["skeleton"])
        previous = (session.get("opening") or {}).get("skeleton") or {}
        # A change of route does not decide the fate of earlier deferred work.
        # An explicit list, including [], is the complete replacement.
        if "deferred" not in skeleton and "deferred" in previous:
            skeleton["deferred"] = deepcopy(previous["deferred"])
        opening["skeleton"] = skeleton
    elif (session.get("opening") or {}).get("skeleton") is not None:
        opening["skeleton"] = session["opening"]["skeleton"]
    session.update(opening_presented=True, opening=opening)
    from .lesson_segments import adopt_route
    adopt_route(state, request, p["session_id"], session)
    return [put("session", p["session_id"], session)]


def _ticket_issue(state, request, p):
    fields(p, "ticket_id", "session_id", "block_id", "body_sha256")
    decision = require_student_decision(request, ("continue", "enter", "present", "继续", "进入", "呈现", "重讲", "下一块"), error_code="UNBOUND_DECISION")
    _new(state, "ticket", p["ticket_id"])
    session, activity, course = _context(state, request, p["session_id"])
    require(activity.get("opening_confirmed") or session.get("opening_presented"), "OPENING_REQUIRED", "The lesson route must be shown before entering its first block.")
    checked = _class_check_handled(state, request, p["session_id"], session)
    # The learner's setting is read only when the course has open mistakes, so other lessons need no student version.
    require(checked or not _course_has_open_mistakes(state, activity["course_id"]) or class_start_retest(state, course) == "when_due", "RETEST_CHECK_FIRST",
            "This class has open mistakes: complete or explicitly handle its check, or record the learner's actual skip.")
    block = _read(state, request, "block", p["block_id"])
    require(block["activity_id"] == session["activity_id"] and block["status"] == "planned", "BLOCK_NOT_AVAILABLE", "Permission must name one new block of this activity.")
    _block_criterion(state, p["block_id"], block)
    require(p["body_sha256"] == block["body_sha256"], "OFFERED_BODY_CHANGED", "Permission binds the exact body offered for the next block.")
    cursor = _cursor(state, request, session["activity_id"])
    require(cursor.get("waiting_for") in {"authorization", "ready", "start"}, "PREVIOUS_GATE_OPEN", "Comprehension, feelings and questions must close before the next block.")
    require(not _unclosed_questions(state, session["activity_id"], gate=True), "QUESTIONS_OPEN", "Unclosed questions cannot be hidden by moving to another block.")
    require(not any(x.get("session_id") == p["session_id"] and x.get("purpose") == "next_block" and x.get("status") == "issued" for _, x in _objects(state, "ticket")), "TICKET_ALREADY_ISSUED", "Only one unconsumed next-block permission is allowed.")
    if _textbook(course, activity):
        prep = get(state, "preparation", session["preparation_id"]); lm = get(state, "lessonmap", prep["lessonmap_id"])
        require(p["block_id"] in lm["block_ids"], "BLOCK_OUTSIDE_SCOPE", "Block is outside the prepared map.")
        from .lesson_segments import require_adopted
        require_adopted(state, p["session_id"], session, lm, p["block_id"])
    ticket = {"purpose": "next_block", "session_id": p["session_id"], "activity_id": session["activity_id"], "block_id": p["block_id"], "body_sha256": p["body_sha256"], "status": "issued", "decision": decision}
    effects = []
    if episode_evidence.rules6():
        if "session_teaching_mode" in p:
            session["teaching_mode"] = episode_evidence.teaching_mode(p["session_teaching_mode"])
            session["teaching_mode_decision"] = deepcopy(decision)
            effects.append(put("session", p["session_id"], session))
        mode = p.get("teaching_mode", session.get("teaching_mode", course.get("teaching_mode")))
        if mode is None:
            student = get(state, "student", "current", False) or {}
            mode = student.get("teaching_mode", "handout_guided")
        ticket["teaching_mode"] = episode_evidence.teaching_mode(mode)
    return effects + [put("ticket", p["ticket_id"], ticket)]


def _block_present(state, request, p):
    fields(p, "session_id", "ticket_id", "block_id", "body_sha256")
    _teacher(request); session, activity, course = _context(state, request, p["session_id"])
    ticket = _read(state, request, "ticket", p["ticket_id"]); block = _read(state, request, "block", p["block_id"])
    require(ticket.get("purpose") == "next_block" and ticket.get("status") == "issued", "TICKET_SPENT", "An unused next-block ticket is required.")
    require(ticket["session_id"] == p["session_id"] and ticket["block_id"] == p["block_id"] and ticket["activity_id"] == session["activity_id"], "TICKET_SCOPE", "Permission does not cover this session and block.")
    require(ticket["body_sha256"] == block["body_sha256"] and digest(block["body"]) == block["body_sha256"],
            "TICKET_BODY_STORED_INVALID", "The retained ticket and block body do not agree.")
    require(p["body_sha256"] == block["body_sha256"], "BODY_CHANGED", "Requested block body differs from the authorized body.")
    require(block["status"] == "planned", "BLOCK_ALREADY_PRESENTED", "This block has already been introduced.")
    criterion = _block_criterion(state, p["block_id"], block)
    mode = ticket.get("teaching_mode", "handout_guided")
    if mode == "stepwise_qa":
        require(version(state, "ticket", p["ticket_id"]) <= state["revision"]
                and version(state, "criterion", block["criterion_id"]) <= state["revision"]
                and not criterion.get("recovery"), "CRITERION_TOO_LATE",
                "Save the criterion and student ticket in a prior transaction before starting stepwise answers.")
    cursor = _cursor(state, request, session["activity_id"])
    require(cursor.get("waiting_for") in {"authorization", "ready", "start"} and not _unclosed_questions(state, session["activity_id"], gate=True), "PREVIOUS_GATE_OPEN", "An earlier gate is still open.")
    previous = cursor.get("block_id")
    if previous:
        old = _read(state, request, "block", previous)
        old_pages = {x["page_id"] for x in old["source_refs"]}; new_pages = {x["page_id"] for x in block["source_refs"]}
        if new_pages != old_pages and _textbook(course, activity):
            fields(p, "page_turn")
            turn = p["page_turn"]
            fields(turn, "announced_page_id", "classroom_tree", "previous_page_coverage")
            require(turn["announced_page_id"] in new_pages, "PAGE_TURN_IDENTITY", "Announce the actual new page before its body.")
            _text(turn["classroom_tree"], "classroom_tree")
            previous_pages = (old_pages - new_pages) or old_pages
            for bid, candidate in _objects(state, "block"):
                if bid != p["block_id"] and candidate.get("activity_id") == session["activity_id"] and previous_pages.intersection(x["page_id"] for x in candidate.get("source_refs", [])):
                    candidate = _read(state, request, "block", bid)
                    require(candidate.get("coverage") in {"covered", "explicitly_deferred", "outside_active_lesson_boundary"}, "PAGE_COVERAGE_OPEN", "The previous page contains an unaccounted block.")
                    require(turn["previous_page_coverage"].get(bid) == candidate["coverage"], "PAGE_COVERAGE_MISMATCH", "The displayed coverage must match recorded coverage.")
    ticket.update(status="consumed", consumed_by=request.get("request_id"))
    block.update(status="presented", presented_in=p["session_id"], teaching_mode=mode)
    activity["opening_confirmed"] = True
    cursor.update(block_id=p["block_id"], position=block["teacher_title"], waiting_for="confirmation", pending_body=None, next_action="student_response", body_sha256=block["body_sha256"],
                  gate={"responses_from": len(block.get("responses", [])), "judgments_from": len(block.get("judgments", [])), "feelings_from": len(block.get("feelings", []))})
    return [put("ticket", p["ticket_id"], ticket), put("block", p["block_id"], block), put("cursor", session["activity_id"], cursor), put("activity", session["activity_id"], activity)]


def _block_criterion(state, block_id, block):
    """Do not authorize or present a block whose comprehension cannot be saved."""
    criterion = get(state, "criterion", block["criterion_id"], False) if block.get("criterion_id") else None
    require(bool(block.get("criterion_id")), "BLOCK_CRITERION_REQUIRED",
            "Create this block's comprehension criterion with criterion.create before issuing permission or presenting it.")
    require(criterion is not None and criterion.get("target_kind") == "block" and criterion.get("target_id") == block_id,
            "BLOCK_CRITERION_STORED_INVALID", "The retained comprehension criterion must target this exact block.")
    return criterion


def _current_block(state, request, p):
    session, activity, course = _context(state, request, p["session_id"])
    cursor = _cursor(state, request, session["activity_id"])
    require(cursor.get("block_id") == p["block_id"], "NOT_CURRENT_BLOCK", "Only the current block can receive this interaction.")
    block = _read(state, request, "block", p["block_id"])
    require(block["activity_id"] == session["activity_id"], "BLOCK_ACTIVITY_MISMATCH", "Block belongs to another activity.")
    return session, activity, course, cursor, block


def _comprehension_submit(state, request, p):
    fields(p, "session_id", "block_id", "response_id", "answer")
    student = require_student(request)
    session, activity, course, cursor, block = _current_block(state, request, p)
    require(cursor["waiting_for"] in OPEN_GATES, "WRONG_GATE", "This block's confirmation gate is not open.")
    _text(p["answer"], "answer")
    require(student["text"] == p["answer"], "ANSWER_ATTRIBUTION", "Preserve the student's actual submitted words.")
    require(not any(x["response_id"] == p["response_id"] for x in block["responses"]), "RESPONSE_EXISTS", "A response identity cannot be reused.")
    fields(block, "criterion_id")
    criterion = get(state, "criterion", block["criterion_id"])
    response = {"response_id": p["response_id"], "answer": p["answer"], "student": student, "criterion_id": block["criterion_id"], "blob_refs": deepcopy(p.get("blob_refs", []))}
    if criterion.get("recovery"):
        response["criterion_recovery"] = deepcopy(criterion["recovery"])
    if episode_evidence.rules5():
        response.update(session_id=p["session_id"], occurred=episode_evidence.occurrence(p.get("answer_occurred")),
                        criterion_frozen_before_answer=not bool(criterion.get("recovery")))
        if response["occurred"]["refs"]:
            episode_evidence._assert_refs(state, response["occurred"]["refs"], course_id=activity["course_id"])
        if "relates_to" in p:
            response["relates_to"] = _followup_relation(state, p["relates_to"], activity["course_id"], response["occurred"])
        if p.get("variant_id"):
            variant = _read(state, request, "variant", p["variant_id"])
            require(variant.get("block_id") == p["block_id"] and variant["activity_id"] == session["activity_id"],
                    "RETEST_VARIANT", "Bind a block probe to its actual prepared variant before receiving the answer.")
            response["variant_id"] = p["variant_id"]
            response["observed_exposure"] = _variant_exposure(p["variant_id"], variant)
    block["responses"].append(response)
    if episode_evidence.rules5() and "episode_facts" in p:
        _retain_submit_facts(state, "block", p["block_id"], block, "response_id", p["response_id"], p["episode_facts"])
    return [put("block", p["block_id"], block)]


def _require_complete_retest_slots(state, activity_id, target, problem_ids):
    """Block premature criterion freezing on lesson_probes while active retest mistake slots lack probes."""
    course_id = target.get("course_id") or next(
        (act.get("course_id") for aid, act in _objects(state, "activity") if aid == activity_id),
        None,
    )
    all_sessions = dict(_objects(state, "session"))
    active_session_refs = set()
    for sid, sess in all_sessions.items():
        if sess.get("activity_id") == activity_id and sess.get("status") == "active":
            active_session_refs.add(sid)
            active_session_refs.add(_class_anchor(sid, sess))
            prev = (sess.get("class_continuation") or {}).get("previous_session_id")
            seen_prev = {sid}
            while prev and prev not in seen_prev:
                seen_prev.add(prev)
                active_session_refs.add(prev)
                prev_sess = all_sessions.get(prev)
                if not prev_sess:
                    break
                active_session_refs.add(_class_anchor(prev, prev_sess))
                prev = (prev_sess.get("class_continuation") or {}).get("previous_session_id")

    required_mistakes = []
    matched_plans = []
    for plan_id, plan in _objects(state, "retest_plan"):
        if course_id is not None and plan.get("course_id") != course_id:
            continue
        if plan.get("status") != "pending":
            continue
        execution = plan.get("execution") or {}
        if execution.get("status") not in {None, "running"}:
            continue
        exec_activity = execution.get("activity_id")
        if exec_activity is not None:
            if exec_activity != activity_id:
                continue
        else:
            plan_session_refs = {
                plan.get("session_id"),
                plan.get("claimed_session_id"),
                *plan.get("session_ids", []),
                execution.get("current_session_id"),
                execution.get("class_session_id"),
            } - {None}
            if not (active_session_refs & plan_session_refs):
                continue
        unresolved = retests._plan_unresolved_mistake_ids(plan)
        if episode_evidence.rules10():
            unresolved = [mid for mid in unresolved if retests._active_cause(state, get(state, "mistake", mid, False) or {})]
        if unresolved:
            matched_plans.append(plan_id)
            for mid in unresolved:
                if mid not in required_mistakes:
                    required_mistakes.append(mid)

    if not required_mistakes:
        return

    variants = dict(_objects(state, "variant"))
    covered_mistakes = set()
    for pid in problem_ids:
        vid = (target.get("problems", {}).get(pid) or {}).get("variant_id")
        if vid and vid in variants and variants[vid].get("mistake_id"):
            covered_mistakes.add(variants[vid]["mistake_id"])

    missing = [mid for mid in required_mistakes if mid not in covered_mistakes]
    if missing:
        raise DomainError(
            "RETEST_SLOTS_INCOMPLETE",
            f"Cannot freeze criterion while active retest plan slots lack probes in problem_ids for mistakes: {', '.join(missing)}.",
            {"missing_mistake_ids": missing, "plan_ids": matched_plans},
        )


def _criterion_create(state, request, p):
    fields(p, "criterion_id", "target_kind", "target_id", "rubric")
    _teacher(request); _new(state, "criterion", p["criterion_id"])
    require(p["target_kind"] in {"block", "exercise", "exam_bank", "course"}, "INVALID_CRITERION_TARGET", "Criterion targets a block, exercise, exam bank or course process assessment.")
    target = _read(state, request, p["target_kind"], p["target_id"])
    _text(p["rubric"], "rubric")
    allow_partial = p.get("allow_partial_retest_slots", False)
    require(isinstance(allow_partial, bool), "INVALID_PAYLOAD", "allow_partial_retest_slots must be a boolean.")
    data = {k: deepcopy(v) for k, v in p.items() if k != "criterion_id"}
    data["created_by"] = deepcopy(request["actor"])
    if "subparts" in p:
        _criterion_subparts(p)
    if "objectives" in p:
        episode_evidence.validate_objectives(p)
    require("retest_rule" not in p and "retest_target" not in p,
            "OBJECTIVES_INVALID", "Provide problem-specific retest_targets at criterion creation.")
    if "retest_targets" in p:
        retest_targets.freeze(state, request, target, data)
    if p["target_kind"] == "block":
        require(target.get("status") == "planned", "CRITERION_TOO_LATE", "Freeze a comprehension criterion before presenting the block.")
    if p["target_kind"] in {"exercise", "exam_bank"}:
        ids = _problem_ids(p.get("problem_ids"), "problem_ids")
        require(len(ids) == len(set(ids)) and set(ids) <= set(target["problems"]), "CRITERION_PROBLEMS", "Criterion must bind existing problems in one exercise.")
        scores = p.get("max_scores")
        require(isinstance(scores, dict) and set(scores) == set(ids), "CRITERION_SCORES", "One maximum score is required per problem.")
        for val in scores.values(): _number(val, "maximum score", 0)
        if "pass_score" in p:
            _number(p["pass_score"], "pass score")
            require(p["pass_score"] <= sum(scores.values()), "INVALID_PASS_SCORE", "Pass score exceeds the rubric maximum.")
        if p["target_kind"] == "exercise" and target.get("carrier_kind") == "lesson_probes" and not allow_partial:
            if set(ids) & set(target.get("retest_ids", [])):
                _require_complete_retest_slots(state, p["target_id"], target, ids)
    if p["target_kind"] == "exam_bank":
        require(not any(e.get("bank_id") == p["target_id"] and e.get("status") in {"open", "submitted", "flagged"} for _, e in _objects(state, "exam")), "CRITERION_TOO_LATE", "Official scoring points must be frozen before the examination starts.")
        points = _list(p.get("scoring_points"), "scoring_points")
        require(len({x["point_id"] for x in points}) == len(points), "POINT_IDENTITIES", "Every scoring point needs a unique identity.")
        totals = {pid: 0 for pid in ids}
        for point in points:
            fields(point, "point_id", "problem_id", "max_score", "page_id", "source_excerpt", "locator")
            _problem_id(point["problem_id"], "scoring_points[].problem_id")
            require(point["problem_id"] in totals, "POINT_PROBLEM", "Scoring points must belong to the bound bank problems.")
            _number(point["max_score"], "point maximum", 0.000001)
            problem = target["problems"][point["problem_id"]]
            paper = target["papers"][problem["paper_id"]]
            page = _page_current(state, request, point["page_id"])
            require(page["source_id"] == paper.get("solution_source_id") and bool(point["source_excerpt"]) and point["source_excerpt"] in page["verified_text"], "OFFICIAL_SCORING_SOURCE", "Each scoring point must cite verified official solution text.")
            totals[point["problem_id"]] += point["max_score"]
        require(totals == scores, "POINT_TOTAL", "Problem maxima must equal their frozen official scoring point totals.")
    if p["target_kind"] == "course":
        require(p.get("purpose") == "exam_process", "CRITERION_PURPOSE", "A course criterion here is the independently frozen process-assessment rubric.")
        ids = _list(p.get("metric_ids"), "metric_ids")
        require(len(ids) == len(set(ids)) and isinstance(p.get("max_scores"), dict) and set(p["max_scores"]) == set(ids), "CRITERION_SCORES", "Freeze one maximum per process metric.")
        for score in p["max_scores"].values(): _number(score, "process metric maximum", .000001)
        require(not any(e.get("course_id") == p["target_id"] and e.get("status") in {"open", "submitted", "flagged"} for _, e in _objects(state, "exam")), "CRITERION_TOO_LATE", "Freeze process grading before opening the examination.")
        target["process_criterion_id"] = p["criterion_id"]
    else: target["criterion_id"] = p["criterion_id"]
    return [put("criterion", p["criterion_id"], data), put(p["target_kind"], p["target_id"], target)]


def _comprehension_record(state, request, p):
    fields(p, "session_id", "block_id", "response_id", "criterion_id", "verdict", "rationale")
    teacher = _teacher(request)
    session, activity, course, cursor, block = _current_block(state, request, p)
    require(cursor["waiting_for"] in OPEN_GATES, "WRONG_GATE", "This block's confirmation gate is not open.")
    criterion = get(state, "criterion", p["criterion_id"])
    require(criterion["target_kind"] == "block" and criterion["target_id"] == p["block_id"], "CRITERION_TARGET", "The criterion does not judge this block.")
    response = next((r for r in block["responses"] if r["response_id"] == p["response_id"]), None)
    require(response is not None, "RESPONSE_MISSING", "A judgment must point to an actual student answer.")
    require(response.get("criterion_id") == p["criterion_id"], "CRITERION_CHANGED", "Judge the answer under its frozen criterion, not a later rubric.")
    require(not any(j["response_id"] == p["response_id"] for j in block["judgments"]), "ALREADY_JUDGED", "Do not silently regrade a historical answer.")
    require(p["verdict"] in ({"correct", "incorrect", "partial", "uncertain"} if episode_evidence.rules5() else {"correct", "incorrect", "uncertain"}),
            "INVALID_VERDICT", "Unsupported comprehension judgment.")
    _text(p["rationale"], "rationale")
    judgment = {k: deepcopy(p[k]) for k in ("response_id", "criterion_id", "verdict", "rationale")}
    judgment["teacher"] = teacher
    if criterion.get("recovery"):
        judgment.update(recovery=deepcopy(criterion["recovery"]), evidence_class="retrospective_evaluation", independent=False)
    cursor.setdefault("evidence_refs", []).append({"kind": "block_response", "block_id": p["block_id"], "response_id": p["response_id"]})
    return _apply_judgment(state, p, session, cursor, block, judgment)


def _apply_judgment(state, p, session, cursor, block, judgment):
    if "step_summary" in p:
        summary = p["step_summary"]
        require(isinstance(summary, dict) and isinstance(summary.get("summary"), str) and summary["summary"].strip(),
                "STEP_SUMMARY", "Retain the actual stepwise reasoning summary separately from the student's original answer.")
        if summary.get("evidence_refs"):
            episode_evidence._assert_refs(state, summary["evidence_refs"], course_id=session["course_id"])
        judgment["step_summary"] = deepcopy(summary)
    if episode_evidence.rules5():
        episode = {"kind": "block", "id": p["block_id"], "response_id": p["response_id"]}
        basis = episode_evidence.answer_basis(state, episode)
        jid = p.get("judgment_id", f'{p["response_id"]}/{len(block["judgments"])}')
        _text(jid, "judgment_id")
        require(not any(row.get("judgment_id") == jid for row in block["judgments"]),
                "EPISODE_DECLARATION_TARGET", "Judgment identities cannot be reused.")
        judgment["judgment_id"] = jid
        if "corrects" in judgment:
            previous = episode_evidence.read_episode(state, episode)["assessment"]
            if previous:
                judgment["corrects"]["judgment_ref"] = previous["judgment_ref"]
        ref = {"kind": "block", "id": p["block_id"], "member": {"response_id": p["response_id"], "judgment_id": jid}}
        _add_vector(state, episode, basis, ref, judgment, judgment, p.get("evidence"))
    gate = cursor.get("gate") or {}
    at_gate = block["responses"][gate.get("responses_from", 0):]
    if not at_gate or at_gate[-1]["response_id"] != judgment["response_id"]:
        # A later answer at this gate replaced this one: its judgment is kept but decides no status, coverage or gate.
        judgment["latest_at_gate"] = False
        block["judgments"].append(judgment)
        _gate_settle(state, cursor, block, session["activity_id"], session_id=p["session_id"])
        return [put("block", p["block_id"], block), put("cursor", session["activity_id"], cursor)]
    block["judgments"].append(judgment)
    if judgment["verdict"] == "correct":
        block.update(status="understood", coverage="covered")
    elif block.get("status") in ("understood", "feeling_recorded"):
        # DEV13c-5 #10 (13c-1b n1): the latest judgment is not correct, so the block shows presented again; coverage stays.
        block["status"] = "presented"
    cursor["judgement"] = deepcopy(judgment)
    _gate_settle(state, cursor, block, session["activity_id"], session_id=p["session_id"])
    if judgment["verdict"] != "correct" and cursor["waiting_for"] == "confirmation":
        cursor["next_action"] = "address_response"
    return [put("block", p["block_id"], block), put("cursor", session["activity_id"], cursor)]


def _comprehension_correct(state, request, p):
    """Correct the judgment of the learner's latest answer while its gate is open, on the learner's objection (`student`)
    or on the teacher's own reading. The earlier judgment stays, the frozen criterion still applies and the record says
    who raised it; the standing judgment of an answer is its last one."""
    fields(p, "session_id", "block_id", "response_id", "verdict", "rationale")
    teacher = _teacher(request)
    session, activity, course, cursor, block = _current_block(state, request, p)
    require(cursor["waiting_for"] in OPEN_GATES, "WRONG_GATE", "This block's confirmation gate is not open.")
    standing = _gate_judgment(cursor, block)
    require(standing is not None and standing["response_id"] == p["response_id"], "CORRECTION_TARGET",
            "Only the judgment of the learner's latest answer at this open gate can be corrected; an unjudged answer is judged.")
    require(p["verdict"] in ({"correct", "incorrect", "partial", "uncertain"} if episode_evidence.rules5() else {"correct", "incorrect", "uncertain"}),
            "INVALID_VERDICT", "Unsupported comprehension judgment.")
    require(p["verdict"] != standing["verdict"], "CORRECTION_UNCHANGED", "A correction changes the verdict.")
    _text(p["rationale"], "rationale")
    require(not any(m.get("block_id") == p["block_id"] and m.get("response_id") == p["response_id"] for _, m in _objects(state, "mistake")),
            "CORRECTION_MISTAKE_RECORDED", "A formal mistake cites this answer; its judgment stays and the mistake follows its own workflow.")
    judgment = {"response_id": p["response_id"], "criterion_id": standing["criterion_id"], "verdict": p["verdict"], "rationale": p["rationale"], "teacher": teacher,
                "corrects": {"verdict": standing["verdict"], "rationale": standing["rationale"]}, "initiated_by": "teacher"}
    if standing.get("recovery"):
        judgment.update(recovery=deepcopy(standing["recovery"]), evidence_class="retrospective_evaluation", independent=False)
    if p.get("student") is not None:
        judgment.update(initiated_by="learner", student=require_student({**request, "actor": p["student"]}))
    cursor.setdefault("evidence_refs", []).append({"kind": "judgment_correction", "block_id": p["block_id"], "response_id": p["response_id"]})
    if standing["verdict"] == "correct" and not _other_answer_correct(block, p["response_id"]):
        # The withdrawn pass was the block's only coverage: uncovered again, or explicitly deferred while a deferral stands.
        block["coverage"] = "explicitly_deferred" if block.get("deferral") else "uncovered"
    return _apply_judgment(state, p, session, cursor, block, judgment)


def _comprehension_assess(state, request, p):
    """One atomic answer+judgment plan; both attributions remain explicit."""
    _teacher(request)
    fields(p, "student", "answer", "response_id", "criterion_id", "verdict", "rationale")
    require(isinstance(p["student"], dict), "STUDENT_DECISION_REQUIRED", "Preserve the actual attributed student response.")
    submitted = _comprehension_submit(state, {**request, "actor": p["student"]}, p)
    if episode_evidence.rules5() and p.get('evidence'):
        target = {'kind': 'block', 'id': p['block_id'], 'response_id': p['response_id']}
        for _, _, ref in episode_evidence._reference_fields(p['evidence'], 'evidence'):
            if ref != episode_evidence._answer_ref(target):
                episode_evidence._assert_refs(state, [ref])
    working = deepcopy(state)
    for effect in submitted:
        name = key(effect["kind"], effect["id"])
        old = state["objects"].get(name)
        working["objects"][name] = {"kind": effect["kind"], "id": effect["id"], "version": old["version"] if old else state["revision"], "data": deepcopy(effect["data"])}
    judged = _comprehension_record(working, request, p)
    merged = {key(effect["kind"], effect["id"]): effect for effect in submitted + judged}
    return list(merged.values())


def _comprehension_recover(state, request, p):
    """Save an omitted criterion and the real answer without inventing a prior freeze.

    This is a retrospective classroom-record repair, never independent evidence.
    All effects publish together; ordinary criterion.create keeps its timing rule.
    """
    names = {"session_id", "block_id", "criterion_id", "rubric", "student", "answer", "response_id",
             "verdict", "rationale", "omission_reason", "answer_reference", "recovered_at"}
    fields(p, *sorted(names))
    require(set(p) <= names | {"blob_refs", "governance_issue_id", "answered_at", "answer_recorded_at"}, "RECOVERY_FIELDS",
            "Recovery accepts only the omitted criterion, actual answer, evaluation and explicit retrospective provenance.")
    teacher = _teacher(request)
    require(isinstance(p["student"], dict), "STUDENT_DECISION_REQUIRED", "Preserve the actual attributed student response.")
    student = require_student({**request, "actor": p["student"]})
    session, activity, course, cursor, block = _current_block(state, request, p)
    require(cursor.get("waiting_for") in OPEN_GATES, "WRONG_GATE", "This block's confirmation gate is not open.")
    require(block.get("status") == "presented" and bool(block.get("presented_in")), "RECOVERY_NOT_PRESENTED",
            "Recovery applies only to an already-presented block; prepare new blocks with criterion.create.")
    require(not block.get("criterion_id") and not any(c.get("target_kind") == "block" and c.get("target_id") == p["block_id"]
                for _, c in _objects(state, "criterion")), "RECOVERY_CRITERION_EXISTS",
            "Recovery cannot replace, rebind or reinterpret an existing block criterion.")
    require(not block.get("responses") and not block.get("judgments"), "RECOVERY_EVIDENCE_EXISTS",
            "Recovery cannot rewrite previously saved responses or judgments.")
    _new(state, "criterion", p["criterion_id"])
    for name in ("rubric", "answer", "response_id", "rationale", "omission_reason", "answer_reference"):
        _text(p[name], name)
    require(student["text"] == p["answer"], "ANSWER_ATTRIBUTION", "Preserve the student's actual submitted words.")
    require(p["verdict"] in {"correct", "incorrect", "uncertain"}, "INVALID_VERDICT", "Unsupported comprehension judgment.")
    recovered_at = _timestamp(p["recovered_at"])
    for name in ("answered_at", "answer_recorded_at"):
        if p.get(name) is not None:
            require(recovered_at >= _timestamp(p[name]), "RECOVERY_TIME_ORDER",
                    "Criterion recovery cannot precede the reported answer or its retained evidence.")
    recovery = {"action": "comprehension.recover", "request_id": request.get("request_id"),
                "session_id": p["session_id"], "presentation_session_id": block["presented_in"],
                "omission_reason": p["omission_reason"], "answer_reference": p["answer_reference"],
                "answered_at": p.get("answered_at"), "answer_time_basis": "reported" if p.get("answered_at") is not None else "unknown",
                "answer_recorded_at": p.get("answer_recorded_at"), "recovered_at": p["recovered_at"],
                "criterion_timing": "after_presentation_and_answer", "frozen_before_presentation": False,
                "frozen_before_response": False, "evidence_class": "retrospective_evaluation", "independent": False}
    if "governance_issue_id" in p:
        _text(p["governance_issue_id"], "governance issue annotation")
        recovery["governance_issue_id"] = p["governance_issue_id"]
    criterion = {"target_kind": "block", "target_id": p["block_id"], "rubric": p["rubric"],
                 "created_by": teacher, "recovery": deepcopy(recovery)}
    block["criterion_id"] = p["criterion_id"]
    block["responses"].append({"response_id": p["response_id"], "answer": p["answer"], "student": student,
        "criterion_id": p["criterion_id"], "blob_refs": deepcopy(p.get("blob_refs", [])), "recovery": deepcopy(recovery)})
    judgment = {k: deepcopy(p[k]) for k in ("response_id", "criterion_id", "verdict", "rationale")}
    judgment.update(teacher=teacher, recovery=deepcopy(recovery), evidence_class="retrospective_evaluation", independent=False)
    cursor.setdefault("evidence_refs", []).append({"kind": "block_response", "block_id": p["block_id"],
        "response_id": p["response_id"], "evidence_class": "retrospective_evaluation", "independent": False})
    if episode_evidence.rules5():
        response = block["responses"][-1]
        response["session_id"] = block["presented_in"]
        if recovery.get("answered_at"):
            response["occurred"] = {"at": recovery["answered_at"], "quality": "reported", "refs": []}
        state = deepcopy(state)
        for kind, identity, data in (("block", p["block_id"], block), ("criterion", p["criterion_id"], criterion)):
            state["objects"][key(kind, identity)] = {"kind": kind, "id": identity, "data": data, "version": state["revision"]}
    return [put("criterion", p["criterion_id"], criterion)] + _apply_judgment(state, p, session, cursor, block, judgment)


def _feeling_record(state, request, p):
    fields(p, "session_id", "block_id", "disposition")
    student = require_student(request)
    session, activity, course, cursor, block = _current_block(state, request, p)
    require(cursor["waiting_for"] in OPEN_GATES, "WRONG_GATE", "This block's confirmation gate is not open.")
    require(p["disposition"] in {"clear", "question"}, "INVALID_FEELING", "Record whether a question remains.")
    # The three requests have no order (DEV13c-1b); a feeling counts only if given after the correct judgment.
    feeling = {"student": student, "disposition": p["disposition"], "after_judgments": len(block["judgments"])}
    if p["disposition"] == "question":
        # DEV13c-5 #12 (13c-1b Z2): the questions that already existed, so moving on needs one opened after this.
        feeling["question_ids_before"] = sorted(i for i, q in _objects(state, "question") if q.get("activity_id") == session["activity_id"])
    block["feelings"].append(feeling)
    if _gate_requests(state, session["activity_id"], cursor, block)["comprehension"] == "met":
        block["status"] = "feeling_recorded"
    _gate_settle(state, cursor, block, session["activity_id"], session_id=p["session_id"])
    return [put("block", p["block_id"], block), put("cursor", session["activity_id"], cursor)]


def _coverage_decide(state, request, p):
    if "route_item_id" in p:
        from .lesson_segments import coverage_decide
        return coverage_decide(state, request, p)
    fields(p, "block_id", "coverage", "reason")
    student = require_student(request)
    block = _read(state, request, "block", p["block_id"])
    _course_activity(state, request, block["activity_id"])
    require(p["coverage"] in {"explicitly_deferred", "outside_active_lesson_boundary"}, "INVALID_COVERAGE", "Teaching and comprehension, not a coverage command, establish covered.")
    _text(p["reason"], "reason")
    require(block.get("coverage") != "covered", "COVERAGE_HISTORY", "Do not erase completed coverage.")
    block.update(coverage=p["coverage"], coverage_decision={"reason": p["reason"], "student": student})
    return [put("block", p["block_id"], block)]


OPEN_GATES = ("confirmation", "comprehension", "feeling", "questions")
# Old cursors at comprehension/feeling/questions are the same open gate (DEV13c-1b ◆2); new writes use "confirmation".
DEFERRABLE_GATES = OPEN_GATES
REQUEST_ACTIONS = {"comprehension": "student_response", "feeling": "ask_feeling", "questions": "resolve_question"}


def _gate_judgment(cursor, block):
    """The judgment of the learner's latest answer since the gate opened, or None while it is unjudged (X m2, m3)."""
    gate = cursor.get("gate") or {}
    responses = block.get("responses", [])[gate.get("responses_from", 0):]
    if not responses:
        return None
    return _standing_judgment(block.get("judgments", [])[gate.get("judgments_from", 0):], responses[-1]["response_id"])


def _other_answer_correct(block, response_id):
    standing = (_standing_judgment(block.get("judgments", []), r["response_id"]) for r in block.get("responses", []) if r["response_id"] != response_id)
    return any(j and j["verdict"] == "correct" and j.get("latest_at_gate", True) for j in standing)


def _gate_facts(cursor, block):
    """(comprehension met, a clear feeling after it, a question said to remain after it) for the open gate."""
    judgment = _gate_judgment(cursor, block)
    comprehension = bool(judgment) and judgment.get("verdict") == "correct"
    gate = cursor.get("gate") or {}
    feelings = block.get("feelings", [])[gate.get("feelings_from", 0):]
    last = feelings[-1] if feelings else None
    count = len(block.get("judgments", []))
    after = bool(comprehension and last and last.get("after_judgments", count) >= count)
    return comprehension, after and last.get("disposition") == "clear", after and last.get("disposition") == "question"


def _gate_requests(state, activity_id, cursor, block, closing=()):
    """The three requests of a block's one confirmation gate, computed from the block's own records (DEV13c-1b ◆b).

    Comprehension: the learner's latest answer since the gate opened is judged correct. Feeling: the latest feeling since
    the gate opened is clear and was given after that judgment (feelings saved before this version count as given after
    it). Questions: no open question holding a gate in the activity (questions being closed in this request excluded),
    and the learner's latest feeling after the correct judgment is not "a question remains" (it may come before the
    question itself is recorded). Only comprehension is required to move on: the teacher may proceed without the other
    two (◆5)."""
    comprehension, feeling, said_question = _gate_facts(cursor, block)
    questions = not said_question and not [i for i, _ in _unclosed_questions(state, activity_id, gate=True) if i not in closing]
    return {"comprehension": "met" if comprehension else "pending", "feeling": "met" if feeling else "pending",
            "questions": "met" if questions else "pending"}


def gate_requests(state, activity_id):
    """Read-only: the current block's three requests, or None when the activity has no current block."""
    cursor = get(state, "cursor", activity_id, required=False) or {}
    block = get(state, "block", cursor["block_id"], required=False) if cursor.get("block_id") else None
    return _gate_requests(state, activity_id, cursor, block) if block is not None else None


def _gate_settle(state, cursor, block, activity_id, closing=(), session_id=None):
    """Close the gate when all three requests are met (◆1 a); otherwise keep it open as "confirmation" (◆2)."""
    requests = _gate_requests(state, activity_id, cursor, block, closing)
    pending = [name for name in ("comprehension", "feeling", "questions") if requests[name] == "pending"]
    if pending:
        # Resolve a remaining question before asking for the feeling again.
        first = "questions" if "comprehension" not in pending and "questions" in pending else pending[0]
        action = REQUEST_ACTIONS[first]
        gate = cursor.get("gate") or {}
        if first == "comprehension" and block.get("responses", [])[gate.get("responses_from", 0):] and _gate_judgment(cursor, block) is None:
            action = "judge_response"  # DEV13c-5 #11 (13c-1b N6): the learner's latest answer waits for the teacher's judgment
        cursor.update(waiting_for="confirmation", next_action=action)
        return requests
    block["status"] = "feeling_recorded"
    _gate_close(cursor, block, "confirmation_gate", session_id)
    return requests


def _gate_close(cursor, block, closed_by, session_id):
    """End the gate; a revisit's pause ends here (◆3 b) with no new block status (◆4 a), citing what closed it."""
    deferral = block.get("deferral") or {}
    if "revisit" in deferral and "resolution" not in deferral:
        resolution = {"session_id": session_id or deferral["revisit"].get("session_id"),
                      "judgment_response_id": _gate_judgment(cursor, block)["response_id"], "closed_by": closed_by}
        if closed_by == "confirmation_gate":
            resolution["feeling_index"] = len(block["feelings"]) - 1
        deferral["resolution"] = resolution
        block["coverage"] = "covered"
    _leave_revisit(cursor)


def _leave_revisit(cursor):
    """Leave the block's gate. After a revisit the cursor returns to where the lesson was, waiting state included (X m4)."""
    back = cursor.pop("revisit_return", None) or {}
    cursor.pop("gate", None)
    cursor.update(waiting_for=back.get("waiting_for") or "authorization", next_action=back.get("next_action") or "name_next_block")
    if back:
        cursor.update(block_id=back.get("block_id"), position=back.get("position"), body_sha256=back.get("body_sha256"))


def _block_confirm(state, request, p):
    """Leaving a block's gate other than by meeting its three requests (DEV13c-1b ◆e C, ◆k c, ◆5): the learner pauses it
    or goes back to a paused block; the teacher moves on after the correct judgment."""
    fields(p, "session_id", "block_id", "outcome")
    handlers = {"deferred": _block_defer, "revisit": _block_revisit, "proceed": _block_proceed}
    require(p["outcome"] in handlers, "CONFIRM_OUTCOME",
            "Use outcome deferred (the learner pauses this block), revisit (the learner goes back to a paused block) or proceed "
            "(the teacher moves on after the correct judgment); the gate also closes by itself when its three requests are met.")
    return handlers[p["outcome"]](state, request, p)


def _block_proceed(state, request, p):
    """The teacher closes the gate once the learner's answer is judged correct, when the learner gives no feeling or
    question (◆5). Comprehension is the one hard request. The teacher's reason and the defaulted requests stay on the
    block; questions still open are carried with it and hold no later gate (◆6)."""
    fields(p, "reason")
    teacher = _teacher(request)
    _text(p["reason"], "reason")
    session, activity, course, cursor, block = _current_block(state, request, p)
    require(cursor.get("waiting_for") in OPEN_GATES, "WRONG_GATE", "This block's confirmation gate is not open.")
    requests = _gate_requests(state, session["activity_id"], cursor, block)
    require(requests["comprehension"] == "met", "PROCEED_COMPREHENSION",
            "Move on only after the learner's latest answer is judged correct; otherwise keep teaching, or the learner may pause the block.")
    counted = sorted(i for i, _ in _unclosed_questions(state, session["activity_id"], gate=True))
    # ◆5 covers a learner who gives no feeling or question; a question they said remains is recorded first, then carried.
    said = _gate_facts(cursor, block)[2]
    before = (block.get("feelings") or [{}])[-1].get("question_ids_before") if said else None
    if before is not None:
        said = not any(q.get("activity_id") == session["activity_id"] and i not in before for i, q in _objects(state, "question"))
    else:
        said = said and not counted
    require(not said, "PROCEED_QUESTION_UNRECORDED",
            "The learner said a question remains: record it in their words with question.open first; it is then carried with the block.")
    if block.get("proceed"):
        block.setdefault("proceed_history", []).append(block.pop("proceed"))
    block["proceed"] = {"teacher": teacher, "reason": p["reason"], "session_id": p["session_id"],
                        "judgment_response_id": _gate_judgment(cursor, block)["response_id"],
                        "defaulted": [name for name in ("feeling", "questions") if requests[name] == "pending"],
                        "carried_question_ids": counted, "question_marks": _question_marks(state, counted)}
    _gate_close(cursor, block, "teacher_proceed", p["session_id"])
    cursor.setdefault("evidence_refs", []).append({"kind": "block_proceed", "block_id": p["block_id"]})
    return [put("block", p["block_id"], block), put("cursor", session["activity_id"], cursor)]


def _block_revisit(state, request, p):
    """The learner goes back to a paused block to pass its gate again (◆3 b). Its suspended questions count again."""
    student = require_student_decision(request, error_code="UNBOUND_DECISION")
    session, activity, course = _context(state, request, p["session_id"])
    cursor = _cursor(state, request, session["activity_id"])
    require(cursor.get("waiting_for") in {"authorization", "ready", "start"}, "PREVIOUS_GATE_OPEN", "Finish or pause the current block before going back.")
    block = _read(state, request, "block", p["block_id"])
    require(block["activity_id"] == session["activity_id"], "BLOCK_ACTIVITY_MISMATCH", "Block belongs to another activity.")
    deferral = block.get("deferral") or {}
    require(block.get("status") == "deferred" and deferral and "revisit" not in deferral, "BLOCK_NOT_DEFERRED", "Only a paused block of this activity can be revisited.")
    if _textbook(course, activity):
        prep = get(state, "preparation", session["preparation_id"]); lm = get(state, "lessonmap", prep["lessonmap_id"])
        require(p["block_id"] in lm["block_ids"], "BLOCK_OUTSIDE_SCOPE", "Go back only to a block inside the prepared map.")
    deferral["revisit"] = {"student": student, "session_id": p["session_id"]}
    cursor["revisit_return"] = {k: cursor.get(k) for k in ("block_id", "position", "body_sha256", "waiting_for", "next_action")}
    cursor.update(block_id=p["block_id"], position=block["teacher_title"], waiting_for="confirmation", next_action="student_response",
                  body_sha256=block["body_sha256"], gate={"responses_from": len(block.get("responses", [])), "judgments_from": len(block.get("judgments", [])), "feelings_from": len(block.get("feelings", [])), "revisit": True})
    cursor.setdefault("evidence_refs", []).append({"kind": "block_revisit", "block_id": p["block_id"]})
    return [put("block", p["block_id"], block), put("cursor", session["activity_id"], cursor)]


def _block_defer(state, request, p):
    """The learner pauses the current block at any of its open gates (DEV13c-1 ◆2, ◆b, ◆d, ◆e=D, ◆g).

    Only the learner's own statement counts. A reason is optional; without one the teacher's inferred learner state
    is required and kept on this block only. The block's open questions are suspended with it and stay open.
    Completed coverage is never erased; no mistake, retest or checkpoint is written.
    """
    fields(p, "session_id", "block_id")
    student = require_student_decision(request, error_code="UNBOUND_DECISION")
    session, activity, course, cursor, block = _current_block(state, request, p)
    require(cursor.get("waiting_for") in DEFERRABLE_GATES, "DEFER_NO_OPEN_GATE", "Only a block whose confirmation gate is open can be deferred.")
    requests = _gate_requests(state, session["activity_id"], cursor, block)
    pending = [name for name in ("comprehension", "feeling", "questions") if requests[name] == "pending"] or ["questions"]
    reason = p.get("reason")
    # Ruling 2026-10-10 (open point 5, C): a block past comprehension keeps coverage=covered; the prior coverage is recorded.
    if block.get("deferral"):
        block.setdefault("deferral_history", []).append(block.pop("deferral"))
    deferral = {"gate": pending[0], "pending_requests": pending, "coverage_before": block.get("coverage"), "student": student,
                "teacher": {"teacher_id": course.get("teacher_id"), "role": "teacher"}, "session_id": p["session_id"]}
    if reason is not None:
        _text(reason, "reason"); deferral["reason"] = reason
    else:
        require(isinstance(p.get("inferred_state"), str) and p["inferred_state"].strip(), "DEFER_INFERENCE_REQUIRED",
                "Without the learner's reason, record the teacher's inferred learner state and say it in the reply.")
        deferral["inferred_state"] = {"text": p["inferred_state"], "by": "teacher"}
    deferral["suspended_question_ids"] = sorted(i for i, _ in _unclosed_questions(state, session["activity_id"], gate=True))
    deferral["question_marks"] = _question_marks(state, deferral["suspended_question_ids"])
    block["status"] = "deferred"
    if block.get("coverage") != "covered":
        block["coverage"] = "explicitly_deferred"
    block["deferral"] = deferral
    _leave_revisit(cursor)
    cursor.setdefault("evidence_refs", []).append({"kind": "block_deferral", "block_id": p["block_id"]})
    return [put("block", p["block_id"], block), put("cursor", session["activity_id"], cursor)]


def _exercise_closure_set(state, request, p):
    """The learner's own per-problem closure setting: protocol or hard (DEV13c-1 ◆3, ◆c). Student level only."""
    fields(p, "policy")
    decision = require_student(request)
    require("scope" not in p or p["scope"] == "student", "EXERCISE_CLOSURE_SCOPE", "The hard gate is a learner setting only; there is no course override.")
    require(p["policy"] in EXERCISE_CLOSURE_POLICIES, "EXERCISE_CLOSURE_POLICY", "Choose protocol or hard.")
    data = _read(state, request, "student", "current")
    data["exercise_problem_closure"] = p["policy"]
    data["exercise_problem_closure_decision"] = decision
    return [put("student", "current", data)]


def _question_problem_backfill(state, request, p):
    """Append an inferred problem reference to an old question by the fixed rule, or withdraw it (DEV13c-1 ◆i).

    The question's text, original body, legacy fields and status are never changed.
    """
    fields(p, "question_id")
    teacher = _teacher(request)
    q = _read(state, request, "question", p["question_id"])
    if p.get("withdraw") is True:
        fields(p, "reason"); _text(p["reason"], "reason")
        require("problem_ref" in q, "BACKFILL_ABSENT", "There is no inferred problem reference to withdraw.")
        q.setdefault("problem_ref_withdrawals", []).append({"problem_ref": q.pop("problem_ref"), "reason": p["reason"], "actor": teacher})
        return [put("question", p["question_id"], q)]
    fields(p, "problem_id")
    require(not q.get("problem_id") and "problem_ref" not in q, "BACKFILL_EXISTS", "This question already names its problem.")
    _read(state, request, "exercise", q["activity_id"])
    result = legacy_problem_ref(state, p["question_id"])
    require(result["status"] == "mapped" and result["problem_id"] == p["problem_id"], "BACKFILL_RULE_MISMATCH",
            "Only the rule's own mapped problem can be backfilled; conflicts and unmapped questions stay unlinked. Rule result: " + json.dumps(result, ensure_ascii=False, sort_keys=True))
    q["problem_ref"] = {"problem_id": result["problem_id"], "provenance": "inferred", "rule": result["rule"], "evidence": result["evidence"], "actor": teacher}
    return [put("question", p["question_id"], q)]


def _session_time(state, p, session_id, activity_id, actor):
    """The session's actual time as learning-day spans (DEV13b-1).

    `time` is one segment or, for a session that ran over several days, a list of segments (one per day). Each known
    segment becomes a timespan whose learning day follows the student's time zone; it feeds retest timing, aged reviews
    and group observations. Unknown time stays on the closed session; read-only
    time reporting retains that gap without creating an invented dated span.
    """
    when = p["time"]
    if isinstance(when, dict) and when.get("quality") == "unknown":
        require(set(when) == {"quality"}, "UNKNOWN_DURATION", "Unknown time has no start or duration.")
        return []
    segments = when if isinstance(when, list) else [when]
    require(bool(segments) and all(isinstance(s, dict) and s.get("quality") in ("exact", "estimated") for s in segments),
            "TIME_QUALITY", "Give each time segment as exact or estimated; use a single {quality: unknown} only when the time is truly unknown.")
    spans, days = [], set()
    for n, segment in enumerate(segments, 1):
        fields(segment, "started_at", "seconds")
        require(isinstance(segment["seconds"], (int, float)) and not isinstance(segment["seconds"], bool) and segment["seconds"] >= 0,
                "DURATION", "Duration must be nonnegative seconds.")
        day = student_learning_day(state, segment["started_at"])
        require(day not in days, "TIME_SEGMENT_DAY", "Give one segment per learning day.")
        days.add(day)
        ident = "session/" + session_id + ("" if len(segments) == 1 else f"/{n}")
        _new(state, "timespan", ident)
        spans.append(put("timespan", ident, {"activity_id": activity_id, "session_id": session_id, "quality": segment["quality"],
                                             "seconds": segment["seconds"], "started_at": segment["started_at"], "learning_day": day,
                                             "provenance": deepcopy(actor), "source": "session.close"}))
    return spans


def _session_close(state, request, p):
    fields(p, "session_id", "time")
    session = _read(state, request, "session", p["session_id"])
    require(session.get("status") == "active", "SESSION_CLOSED", "Only an active session can close.")
    cursor = _cursor(state, request, session["activity_id"])
    spans = _session_time(state, p, p["session_id"], session["activity_id"], request.get("actor", {}))
    if session.get('same_class_as') and spans:
        for identity, other in _objects(state, 'session'):
            if (other.get('same_class_as') or _class_anchor(identity, other)) != session['same_class_as']:
                continue
            for _, recorded in _objects(state, 'timespan'):
                if recorded.get('session_id') != identity or not recorded.get('started_at'):
                    continue
                prior = _timestamp(recorded['started_at']).timestamp()
                for span in spans:
                    start = _timestamp(span['data']['started_at']).timestamp()
                    require(start >= prior + recorded['seconds'] or prior >= start + span['data']['seconds'],
                            'CLASS_TIME_OVERLAP', 'Do not count the same classroom interval twice.')
    session.update(status="closed", saved_cursor=deepcopy(cursor), closed_by=deepcopy(request.get("actor", {})))
    if not spans:
        session["time"] = {"quality": "unknown"}
    effects = [put("session", p["session_id"], session), *spans]
    for tid, ticket in _objects(state, "ticket"):
        if ticket.get("session_id") == p["session_id"] and ticket.get("status") == "issued":
            ticket = _read(state, request, "ticket", tid); ticket.update(status="revoked", reason="session_closed")
            effects.append(put("ticket", tid, ticket))
    return effects + retests.settle_session(state, request, p["session_id"]) + daily_retest.release_session(state, request, p['session_id'])


def _exercise_configure(state, request, p):
    fields(p, "activity_id")
    _teacher(request); _new(state, "exercise", p["activity_id"])
    activity, course = _course_activity(state, request, p["activity_id"])
    require(activity["activity_type"] == "exercise", "NOT_EXERCISE", "Exercise configuration requires an exercise activity.")
    data = {"activity_id": p["activity_id"], "course_id": activity["course_id"], "problems": {}, "source_order": [], "source_order_status": "unconfirmed", "supplemental_ids": [], "teaching_sequence": [], "assistance": [], "attempt_ids": [], "review_ids": []}
    if p.get('purpose') == 'retest':
        daily_retest._daily()
        data['purpose'] = 'retest'
    return [put('exercise', p['activity_id'], data)]


def _problem_add(state, request, p):
    fields(p, "activity_id", "problem_id", "text", "origin")
    exercise = _read(state, request, "exercise", p["activity_id"])
    _course_activity(state, request, p["activity_id"])
    require(p["problem_id"] not in exercise["problems"], "PROBLEM_EXISTS", "Problem identity cannot be reused.")
    _text(p["text"], "problem text")
    effects = []
    if p["origin"] == "teacher_generated":
        opt_in = _student_choice(request, {"请加练", "加练", "我想加练", "request supplement", "extra practice"})
        source = {"origin": "teacher_generated", "opt_in": opt_in}
    else:
        _teacher(request)
        require(p["origin"] == "source", "INVALID_PROBLEM_ORIGIN", "A problem is source-backed or explicitly requested supplemental work.")
        fields(p, "page_id", "source_excerpt", "locator")
        page = _page_current(state, request, p["page_id"]); document = get(state, "source", page["source_id"])
        require(exercise["course_id"] in document["course_ids"] and p["source_excerpt"] in page["verified_text"] and bool(p["source_excerpt"]), "PROBLEM_SOURCE", "Problem must trace to the verified course source.")
        source = {k: deepcopy(p[k]) for k in ("origin", "page_id", "source_excerpt", "locator")}
        if document.get("purpose") in {"exam_paper", "exam_solution"}:
            fields(p, "bank_id", "bank_problem_id")
            _problem_id(p["bank_problem_id"], "bank_problem_id")
            bank = _read(state, request, "exam_bank", p["bank_id"])
            require(p["bank_problem_id"] in bank["problems"], "PROBLEM_MISSING", "Use the bank's original problem identity.")
            problem = bank["problems"][p["bank_problem_id"]]; paper = bank["papers"][problem["paper_id"]]
            require(paper["pool"] == "practice" and problem["page_id"] == p["page_id"] and problem["source_excerpt"] == p["source_excerpt"], "ASSESSMENT_ISOLATION", "Only practice-pool questions may enter teaching, with their original references.")
            require(not any(e.get("bank_id") == p["bank_id"] and e.get("status") in {"open", "submitted", "flagged"} and any(bank["problems"][qid]["paper_id"] == problem["paper_id"] for qid in e["problem_ids"]) for _, e in _objects(state, "exam")), "EXAM_ISOLATION", "A paper currently being examined cannot enter ordinary teaching.")
            source.update(bank_id=p["bank_id"], bank_problem_id=p["bank_problem_id"])
            bank["exposures"].append({"problem_id": p["bank_problem_id"], "reason": "exercise_import", "reference": p["activity_id"], "actor": deepcopy(request["actor"])})
            effects.append(put("exam_bank", p["bank_id"], bank))
    exercise["problems"][p["problem_id"]] = {"text": p["text"], **source}
    if p.get("coverage_checkpoint_ids"):
        ids = _list(p["coverage_checkpoint_ids"], "coverage checkpoints")
        require(len(ids) == len(set(ids)), "COVERAGE_CHECKPOINT", "Do not repeat checkpoint bindings.")
        for ident in ids:
            checkpoint = _read(state, request, "checkpoint", ident)
            original, _ = _course_activity(state, request, checkpoint["activity_id"])
            require(checkpoint.get("status") == "confirmed" and original["course_id"] == exercise["course_id"], "COVERAGE_CHECKPOINT", "Bind an actual confirmed course checkpoint before asking a coverage probe.")
        exercise["problems"][p["problem_id"]]["coverage_checkpoint_ids"] = deepcopy(ids)
    order = "supplemental_ids" if p["origin"] == "teacher_generated" else "source_order"
    exercise.setdefault(order, []).append(p["problem_id"])
    if order == "source_order": exercise["source_order_status"] = "unconfirmed"
    exercise["teaching_sequence"].append(p["problem_id"])
    return effects + [put("exercise", p["activity_id"], exercise)]


def _exercise_reorder(state, request, p):
    fields(p, "activity_id", "teaching_sequence", "reason")
    _teacher(request); exercise = _read(state, request, "exercise", p["activity_id"])
    sequence = _problem_ids(p["teaching_sequence"], "teaching_sequence")
    require(len(sequence) == len(set(sequence)) and set(sequence) == set(exercise["problems"]), "PROBLEM_SEQUENCE", "Reordering cannot drop, duplicate or introduce original or opted-in supplemental problems.")
    _text(p["reason"], "reason")
    exercise["teaching_sequence"] = deepcopy(sequence)
    exercise.setdefault("sequence_history", []).append({"sequence": deepcopy(sequence), "reason": p["reason"], "actor": deepcopy(request["actor"])})
    return [put("exercise", p["activity_id"], exercise)]


def _exercise_source_order(state, request, p):
    """Confirm an explicit original order against named verified source excerpts.

    A teacher, not a lexical/numeric sort, interprets the original order. Older
    imported declarations remain usable but unverified until this action binds
    current sources; historical questions, answers and teaching order stay intact.
    """
    fields(p, "activity_id", "source_order", "source_refs", "reason")
    teacher = _teacher(request); exercise = _read(state, request, "exercise", p["activity_id"])
    _course_activity(state, request, p["activity_id"])
    order = _problem_ids(p["source_order"], "source_order")
    original_ids = {pid for pid, problem in exercise["problems"].items() if problem.get("origin") == "source"}
    require(len(order) == len(set(order)) and set(order) == original_ids, "SOURCE_ORDER", "Confirm every original problem exactly once, without supplemental work.")
    refs = _list(p["source_refs"], "source order references")
    require(len(refs) == len(order) and {_problem_id(r.get("problem_id"), "source_refs[].problem_id") for r in refs} == original_ids,
            "SOURCE_ORDER_EVIDENCE", "Bind one current source reference for each original problem.")
    for ref in refs:
        fields(ref, "problem_id", "page_id", "source_excerpt", "locator")
        page = _page_current(state, request, ref["page_id"]); source = get(state, "source", page["source_id"])
        _text(ref["source_excerpt"], "original source excerpt")
        require(exercise["course_id"] in source["course_ids"]
                and ref["source_excerpt"] in page["verified_text"], "SOURCE_ORDER_EVIDENCE", "Use this course's current verified original source.")
        _text(ref["locator"], "original problem locator")
        old = exercise["problems"][ref["problem_id"]]
        require(source.get("purpose") not in {"exam_paper", "exam_solution"} or old.get("bank_id"),
                "ASSESSMENT_ISOLATION", "Order confirmation cannot admit examination material; use the practice-bank import route first.")
        if old.get("page_id"):
            require(all(ref[name] == old[name] for name in ("page_id", "source_excerpt", "locator")),
                    "SOURCE_ORDER_IDENTITY", "Order confirmation does not replace an existing original question source.")
    _text(p["reason"], "source order confirmation")
    exercise.setdefault("source_order_confirmations", []).append({"previous_order": deepcopy(exercise.get("source_order", [])),
        "source_order": deepcopy(order), "source_refs": deepcopy(refs), "reason": p["reason"], "teacher": teacher,
        "semantic_order_machine_verified": False})
    exercise.update(source_order=deepcopy(order), source_order_status="attributed_confirmed")
    return [put("exercise", p["activity_id"], exercise)]


def _hint_authorize(state, request, p):
    fields(p, "ticket_id", "session_id", "problem_id", "level")
    choices = {"direction": {"方向", "方向提示", "direction"}, "reference": {"资料", "指定资料", "reference"}, "solution": {"完整讲解", "完整解答", "solution"}}
    require(p["level"] in choices, "HINT_LEVEL", "Specify direction, reference or solution permission.")
    decision = _student_choice(request, choices[p["level"]])
    _new(state, "ticket", p["ticket_id"])
    session, activity, course = retests.help_context(state, request, p)
    exercise = _read(state, request, "exercise", session["activity_id"])
    require(p["problem_id"] in exercise["problems"], "PROBLEM_MISSING", "Hint target does not belong to this exercise.")
    ticket = {"purpose": "hint", "session_id": p["session_id"], "activity_id": session["activity_id"], "problem_id": p["problem_id"], "level": p["level"], "status": "issued", "decision": decision}
    if p.get("retest_plan_id"):
        ticket["retest_plan_id"] = p["retest_plan_id"]
    return [put("ticket", p["ticket_id"], ticket)]


def _hint_record(state, request, p):
    fields(p, "session_id", "problem_id", "level", "content")
    _teacher(request); session, activity, course = retests.help_context(state, request, p)
    exercise = _read(state, request, "exercise", session["activity_id"])
    profile = _read(state, request, "student", "current")
    require(p["problem_id"] in exercise["problems"], "PROBLEM_MISSING", "Unknown exercise problem.")
    require(not any(x.get("activity_id") == session["activity_id"] and x.get("status") in {"open", "submitted"} and p["problem_id"] in x.get("problem_ids", []) for _, x in _objects(state, "exam")), "EXAM_ISOLATION", "No help may enter an open examination of this problem.")
    require(p["level"] in {"concept", "reasoning_feedback", "direction", "reference", "solution"}, "HINT_LEVEL", "Unsupported help level.")
    _text(p["content"], "hint content")
    effects = []; permission = None
    gate = profile.get("exercise_hint_gate", "unconfigured")
    participate = None
    if episode_evidence.rules10():
        from .course_methods import teacher_participation
        participate = teacher_participation(state, session["course_id"], p["session_id"], p["problem_id"])
        require(participate is not False or p["level"] == "reasoning_feedback", "HINT_STOPPED",
                "Respect the current request for independent work.")
        require(not any(e.get('status') in ('open', 'submitted', 'flagged') for _, e in _objects(state, 'exam')),
                "EXAM_ISOLATION", "Do not deliver daily guidance in a restricted examination.")
    if p["level"] in {"direction", "reference", "solution"} and gate != "disabled" and (not participate or p.get('ticket_id')):
        fields(p, "ticket_id"); permission = _read(state, request, "ticket", p["ticket_id"])
        require(permission.get("purpose") == "hint" and permission.get("status") == "issued" and permission.get("session_id") == p["session_id"] and permission.get("activity_id") == session["activity_id"] and permission.get("problem_id") == p["problem_id"] and permission.get("level") == p["level"] and permission.get("retest_plan_id") == p.get("retest_plan_id"), "HINT_PERMISSION", "This help requires matching current-session, check-plan and same-level permission.")
        permission["status"] = "consumed"; effects.append(put("ticket", p["ticket_id"], permission))
    if p["level"] in {"concept", "reasoning_feedback"}:
        require(p.get("scope_only") is True, "HINT_SCOPE", "Concept and reasoning feedback must not add problem-specific solution structure.")
    exercise["assistance"].append({"problem_id": p["problem_id"], "level": p["level"], "content": p["content"], "teacher": deepcopy(request["actor"]), "ticket_id": p.get("ticket_id"), "scope_only": p.get("scope_only"), "polluted": p.get("polluted") is True})
    if episode_evidence.rules5():
        event = exercise["assistance"][-1]
        if p.get("retest_plan_id"):
            event["retest_plan_id"] = p["retest_plan_id"]
        event.update(id=p.get("help_id", request.get("request_id")), session_id=p["session_id"],
                     occurred=episode_evidence.occurrence(p.get("occurred")), recorded_ref=request.get("request_id"))
        _text(event["id"], "help_id")
        require(not any(row.get("id") == event["id"] for row in exercise["assistance"][:-1]),
                "EPISODE_DECLARATION_TARGET", "A help event identity cannot be reused.")
        if p.get("source_ref"):
            episode_evidence._assert_refs(state, [p["source_ref"]], course_id=session["course_id"])
            event["source_ref"] = deepcopy(p["source_ref"])
        if event["occurred"]["refs"]:
            episode_evidence._assert_refs(state, event["occurred"]["refs"], course_id=session["course_id"])
        if p.get("window_id"):
            event["window_id"] = _text(p["window_id"], "window_id")
        if p.get("episode"):
            episode = p["episode"]
            basis = episode_evidence.answer_basis(state, episode)
            require(basis and episode["kind"] == "attempt" and episode["problem_id"] == p["problem_id"]
                    and basis["activity_id"] == session["activity_id"], "EPISODE_REF_MISMATCH", "Help must bind the same activity and problem.")
            event["episode"] = deepcopy(episode)
            declaration = {"target": episode, "declaration_id": event["id"], "fact_type": "help_event", "operation": "declare",
                           "reason": "Actual help delivered in the retained session.", "claim": {**event, "source_ref": p.get("source_ref") or {"kind": "exercise", "id": session["activity_id"], "member": {"problem_id": p["problem_id"]}}},
                           "source_refs": [{"kind": "session", "id": p["session_id"]}]}
            effects += episode_evidence.declare(state, request, declaration)
    return effects + [put("exercise", session["activity_id"], exercise)]


def _answers(answers, problems):
    _list(answers, "answers")
    require(all(isinstance(a, dict) for a in answers), "INVALID_ANSWER", "Answers must be objects.")
    ids = [_problem_id(a.get("problem_id"), "answers[].problem_id") for a in answers]
    require(len(ids) == len(set(ids)) and set(ids) <= set(problems), "ATTEMPT_PROBLEMS", "Answers must name distinct problems in this exercise.")
    for answer in answers:
        require(bool(answer.get("text")) or bool(answer.get("blob_refs")), "EMPTY_ANSWER", "Preserve actual answer text or original attachment references.")
        if "text" in answer: _text(answer["text"], "answer text")
        for blob in answer.get("blob_refs", []):
            require(isinstance(blob, dict) and _sha(blob.get("sha256")) and type(blob.get("bytes")) is int and blob["bytes"] >= 0, "INVALID_BLOB_REFERENCE", "Original answer assets require SHA-256 and byte length.")
    return deepcopy(answers)


def _assistance(exercise, ids):
    rank = {"concept": 0, "reasoning_feedback": 0, "direction": 1, "reference": 2, "solution": 3}
    result = {}
    for pid in ids:
        entries = [x for x in exercise["assistance"] if x["problem_id"] == pid]
        unknown = any(x.get("level") == "legacy_unknown" for x in entries)
        result[pid] = {"level": max((x["level"] for x in entries if rank.get(x["level"], 0) > 0), key=lambda x: rank[x], default="legacy_unknown" if unknown else "none"), "polluted": any(x.get("polluted") is True for x in entries), "history_unknown": unknown, "evidence": entries}
    return result


def _attempt_submit(state, request, p):
    fields(p, "attempt_id", "activity_id")
    _new(state, "attempt", p["attempt_id"])
    exercise = _read(state, request, "exercise", p["activity_id"])
    if p.get('message_id'):
        p, student = daily_retest.split_message(request, p, exercise)
    else:
        fields(p, 'answers')
        student = require_student(request)
    activity, course = _course_activity(state, request, p["activity_id"])
    followup = (activity["status"] in ("completed", "closed_incomplete") and p.get('message_id')
                and p.get('followup_session_id'))
    pending_retest = (activity['activity_type'] == 'lesson' and exercise.get('carrier_kind') == 'lesson_probes'
                      and exercise.get('retest_plan_ids') and len(p.get('answers', [])) == 1
                      and p['answers'][0].get('problem_id') in exercise.get('presentations', {}))
    require(activity["status"] == "ongoing" or (episode_evidence.rules10() and
            (activity["activity_type"] == "exercise" or pending_retest) and activity["status"] == "pending_close") or followup,
            "ACTIVITY_NOT_ONGOING", "Submit work to an ongoing activity.")
    require(course.get("status") == "ongoing" and not course.get("paused"), "COURSE_NOT_ONGOING", "Resume the course before submitting new work.")
    cursor = _cursor(state, request, p["activity_id"])
    require(cursor.get("cloud_anchor", {}).get("status") != "pending_mapping", "CLOUD_ANCHOR_PENDING", "Map the pending exercise position before submitting a new attempt.")
    profile = _read(state, request, "student", "current")
    answers = _answers(p["answers"], exercise["problems"])
    rid, link, extra = daily_retest.bind_submission(state, request, p, exercise, answers, activity)
    if not rid:
        fields(exercise, "criterion_id")
        rid = exercise['criterion_id']
    criterion = get(state, "criterion", rid)
    require({a["problem_id"] for a in answers} <= set(criterion["problem_ids"]), "CRITERION_PROBLEMS", "Freeze a criterion for all submitted problems before accepting an attempt.")
    assistance = _assistance(exercise, [a["problem_id"] for a in answers])
    data = {"activity_id": p["activity_id"], "answers": answers, "student": student, "criterion_id": rid,
            "assistance": assistance, "hint_gate": profile.get("exercise_hint_gate", "unconfigured")}
    if link:
        data['submission'] = link
    skips = p.get("skip_problem_ids")
    if skips is not None:
        _problem_ids(skips, "skip_problem_ids")
        submitted = {pid for aid_ in exercise.get("attempt_ids", []) for pid in (a.get("problem_id") for a in (get(state, "attempt", aid_, False) or {}).get("answers", []))}
        require(skips and all(pid in submitted for pid in skips) and len(skips) == len(set(skips)), "SKIP_NOT_SUBMITTED",
                "Declare a skip only for distinct problems already answered in this exercise.")
        data["closure_skips"] = {"problem_ids": list(skips), "student": deepcopy(student)}
    if exercise_closure(state) == "hard":
        # DEV13c-1: open questions on earlier answered problems hold a new attempt unless skipped; questions without a problem never count (◆j).
        submitted = {pid for aid_ in exercise.get("attempt_ids", []) for pid in (a.get("problem_id") for a in (get(state, "attempt", aid_, False) or {}).get("answers", []))}
        now = {a["problem_id"] for a in answers} | set(skips or [])
        holding = sorted(i for i, q in _unclosed_questions(state, p["activity_id"]) if question_problem(q) in submitted - now)
        require(not holding, "PROBLEM_QUESTIONS_OPEN", "The learner's hard gate: close these problem questions or declare a skip when answering: " + ", ".join(holding))
    active = [(sid, s) for sid, s in _objects(state, "session") if s.get("activity_id") == p["activity_id"] and s.get("status") == "active"]
    if followup:
        data['session_id'] = p['followup_session_id']
    elif link and link.get('plan_id') and answers[0]['problem_id'] in exercise.get('presentations', {}):
        data['session_id'] = p['session_id']
    elif link and link.get('plan_id'):
        sid = p.get('session_id') or (active[0][0] if len(active) == 1 else None)
        require(any(identity == sid for identity, _ in active), "ATTEMPT_SESSION", "Use the participating opening session.")
        retests.submission_context(state, request, {**p, 'retest_plan_id': link['plan_id']}, sid, answers)
        data['session_id'] = sid
    elif p.get("session_id"):
        retests.submission_context(state, request, p, p["session_id"], answers)
        require(any(sid == p["session_id"] for sid, _ in active), "ATTEMPT_SESSION", "Answer session belongs to this activity.")
        data["session_id"] = p["session_id"]
    elif len(active) == 1:
        retests.submission_context(state, request, p, active[0][0], answers); data["session_id"] = active[0][0]
    if p.get("submitted_at"):
        _timestamp(p["submitted_at"]); data["submitted_at"] = p["submitted_at"]
    if episode_evidence.rules5():
        data["criterion_frozen_before_answer"] = not bool(criterion.get("recovery"))
        if link and retest_targets.target(criterion, answers[0]["problem_id"]) and not criterion.get("recovery"):
            data["criterion_frozen_before_answer"] = retest_targets.frozen_before_answer(
                state, exercise, answers[0]["problem_id"], rid, link)
        if "answer_occurred" in p:
            data["answer_occurred"] = episode_evidence.occurrence(p["answer_occurred"])
            if data["answer_occurred"]["refs"]:
                episode_evidence._assert_refs(state, data["answer_occurred"]["refs"], course_id=activity["course_id"])
        for answer in answers:
            if "occurred" in answer:
                answer["occurred"] = episode_evidence.occurrence(answer["occurred"])
                if answer["occurred"]["refs"]:
                    episode_evidence._assert_refs(state, answer["occurred"]["refs"], course_id=activity["course_id"])
            pid = answer["problem_id"]
            if "relates_to" in answer:
                answer["relates_to"] = _followup_relation(state, answer["relates_to"], activity["course_id"], answer.get("occurred") or data.get("answer_occurred"))
            problem = exercise["problems"][pid]
            variant_id = problem.get("variant_id")
            previous = [aid for aid in exercise.get("attempt_ids", []) if any(row.get("problem_id") == pid
                        for row in (get(state, "attempt", aid, False) or {}).get("answers", []))]
            if variant_id:
                variant = _read(state, request, "variant", variant_id)
                answer["observed_exposure"] = _variant_exposure(variant_id, variant)
                answer["observed_exposure"]["prior_attempt_count"] = len(previous)
                if previous:
                    answer["observed_exposure"]["kind"] = "repeat"
            else:
                answer["observed_exposure"] = {"kind": "repeat" if previous else "first",
                                               "prior_attempt_count": len(previous),
                                               "lineage_refs": [{"kind": "exercise", "id": p["activity_id"], "member": {"problem_id": pid}}]}
            if link and link.get('continues_first_attempt') and (variant_id or episode_evidence.rules11()):
                original = episode_evidence.answer_basis(state, link.get('first_episode') or link['prior_episode'])
                answer['observed_exposure'] = deepcopy(original['answer']['observed_exposure'])
            window = answer.get("help_window_id")
            if window is not None:
                _text(window, "help_window_id")
                require(not any(prior_answer.get("help_window_id") == window and prior_answer["problem_id"] == pid
                                for aid in exercise.get("attempt_ids", []) for prior_answer in (get(state, "attempt", aid, False) or {}).get("answers", [])),
                        "EPISODE_DECLARATION_TARGET", "A help window belongs to one actual attempt of the problem.")
            targeted = episode_evidence.rules10() and (pid in criterion.get("objectives", {})
                                                     or retest_targets.target(criterion, pid)
                                                     or pid in exercise.get('presentations', {}))
            # A bound opening checkpoint identifies the question even when
            # neither party named a window. A bare plan hint alone does not.
            opening_plan = None
            if episode_evidence.rules11() and not targeted and link and link.get("first_episode"):
                plan = get(state, "retest_plan", link["plan_id"])
                if retests._slot_index(plan, link["slot_index"]).get("checkpoint_id"):
                    opening_plan = link["plan_id"]
            relevant = [row for row in assistance[pid]["evidence"] if not row.get("id") or targeted or
                        row.get("window_id") == window and row.get("session_id") == data.get("session_id") and
                        (opening_plan and row.get("retest_plan_id") == opening_plan or
                         window is not None and (not opening_plan or not row.get("retest_plan_id")))]
            assistance[pid]["evidence"] = relevant
            assistance[pid]["polluted"] = any(row.get("polluted") is True for row in relevant)
            if pid in p.get("episode_facts", {}):
                _retain_submit_facts(state, "attempt", p["attempt_id"], data, "problem_id", pid, p["episode_facts"][pid])
    exercise["attempt_ids"].append(p["attempt_id"])
    return [put("attempt", p["attempt_id"], data), put("exercise", p["activity_id"], exercise)] + extra


def _variant_exposure(variant_id, variant):
    return {"kind": "near_variant", "lineage_refs": [{"kind": "variant", "id": variant_id}],
            "difference_reason": variant["transformation"]}


def _followup_relation(state, relation, course_id, occurred):
    require(isinstance(relation, dict) and set(relation) == {"episode", "step"},
            "EPISODE_REF_INVALID", "An explanation must identify the original episode and actual step.")
    old = episode_evidence.answer_basis(state, relation["episode"])
    prior = episode_evidence._instant(old["occurred"].get("at")) if old else None
    actual = episode_evidence._instant((occurred or {}).get("at"))
    require(old and old["course_id"] == course_id and prior is not None and actual is not None and actual >= prior,
            "EPISODE_REF_MISMATCH", "A follow-up requires the original answer and actual ordered times within the course.")
    _text(relation["step"], "explanation step")
    return deepcopy(relation)


def _retain_submit_facts(state, kind, identity, parent, member, ident, claims):
    require(isinstance(claims, dict) and set(claims) <= {"process", "exposure", "help_coverage"},
            "EPISODE_REF_INVALID", "An answer may retain its actual process, contact and help coverage.")
    episode = {"kind": kind, "id": identity, member: ident}
    pending = deepcopy(state)
    pending["objects"][key(kind, identity)] = {"id": identity, "kind": kind, "version": state["revision"], "data": parent}
    basis = episode_evidence.answer_basis(pending, episode)
    for ref in episode_evidence._reference_fields(claims, "episode_facts"):
        if ref[2] != episode_evidence._answer_ref(episode):
            episode_evidence._assert_refs(state, [ref[2]], course_id=basis["course_id"])
    facts = episode_evidence.validate_inline(pending, episode, basis, claims)
    rows = parent["answers" if kind == "attempt" else "responses"]
    next(row for row in rows if row[member] == ident)["episode_evidence"] = facts


def _add_vector(state, episode, basis, ref, rating, assessment, claims=None):
    require("vector" not in rating, "EPISODE_REF_INVALID", "The runtime derives the vector from retained evidence.")
    if claims is not None:
        rating["episode_evidence"] = episode_evidence.validate_inline(state, episode, basis, claims)
    if "parts" in rating:
        criterion = get(state, "criterion", assessment["criterion_id"])
        points = {point["point_id"]: point for point in criterion.get("scoring_points", [])
                  if point.get("problem_id") == episode.get("problem_id")}
        parts = _list(rating["parts"], "scoring parts", nonempty=False)
        seen = set()
        for part in parts:
            fields(part, "id", "score", "max_score", "evidence_refs")
            require(part["id"] in points and part["id"] not in seen and part["max_score"] == points[part["id"]]["max_score"],
                    "EPISODE_REF_MISMATCH", "Scoring parts must name distinct actual frozen points.")
            _number(part["score"], "part score")
            require(part["score"] <= part["max_score"], "SCORE_RANGE", "Part score exceeds the frozen maximum.")
            episode_evidence._assert_refs(state, part["evidence_refs"], course_id=basis["course_id"])
            seen.add(part["id"])
    vector = episode_evidence.build_vector(state, episode, basis, ref, rating, assessment)
    episode_evidence.verify_vector_consistency(vector)
    rating["vector"] = vector
    return vector


def _review_vectors(state, p, data, *, exam=False):
    if not episode_evidence.rules5():
        return
    for rating in data["ratings"]:
        pid = rating["problem_id"]
        episode = {"kind": "attempt", "id": data["attempt_id"], "problem_id": pid}
        ref = {"kind": "review", "id": p["review_id"], "member": {"problem_id": pid}}
        basis = episode_evidence.answer_basis(state, episode)
        claims = rating.pop("evidence", None)
        if not exam:
            episode_evidence.validate_objective_results(state, episode, basis, rating)
            retest_targets.validate_result(state, episode, basis, rating)
        vector = _add_vector(state, episode, basis, ref, rating, data, claims)
        if not exam:
            independent = episode_evidence.independence(vector)
            rating["independent"] = independent == "verified" and rating["verdict"] == "correct"
            rating["evidence_class"] = ("polluted" if vector["reliability"]["interference"] == "affected" else
                                        "assisted" if independent == "disproved" else "independent" if rating["independent"] else
                                        "unverified" if independent == "unknown" else "not_yet_correct")


def _criterion_subparts(criterion):
    groups = criterion["subparts"]
    require(isinstance(groups, dict) and bool(groups) and set(groups) <= set(criterion.get("problem_ids", [])),
            "SUBPARTS_INVALID", "Map natural subparts to their frozen problem IDs.")
    for pid, parts in groups.items():
        require(isinstance(parts, list) and bool(parts) and all(isinstance(x, dict) and isinstance(x.get("subpart_id"), str)
                and x["subpart_id"].strip() and "subparts" not in x for x in parts)
                and len({x["subpart_id"] for x in parts}) == len(parts), "SUBPARTS_INVALID", "Use unique single-level natural subparts.")
        for part in parts:
            require(type(part.get("max_score")) in (int, float) and part["max_score"] >= 0, "SUBPART_SCORE", "Each subpart has a nonnegative frozen maximum.")
        require(abs(sum(x["max_score"] for x in parts) - criterion.get("max_scores", {}).get(pid, -1)) < 1e-9,
                "SUBPART_TOTAL", "Subpart maxima must sum to the problem maximum.")


def _rating_subparts(criterion, rating):
    frozen = criterion.get("subparts", {}).get(rating["problem_id"])
    if frozen is None and "subparts" not in rating:
        return
    parts = rating.get("subparts")
    require(frozen is not None and isinstance(parts, list) and len(parts) == len(frozen)
            and all(isinstance(x, dict) and "subparts" not in x for x in parts)
            and {x.get("subpart_id") for x in parts} == {x["subpart_id"] for x in frozen},
            "SUBPARTS_INVALID", "Evaluate exactly the natural subparts frozen before the answer.")
    maxima = {x["subpart_id"]: x["max_score"] for x in frozen}
    for part in parts:
        require(type(part.get("score")) in (int, float) and 0 <= part["score"] <= maxima[part["subpart_id"]],
                "SUBPART_SCORE", "Subpart scores stay within their frozen maxima.")
        require(part.get("verdict") in {"correct", "incorrect", "partial", "uncertain"} and isinstance(part.get("rationale"), str) and part["rationale"].strip(),
                "SUBPARTS_INVALID", "Retain each subpart's actual verdict and rationale.")
    require(abs(sum(x["score"] for x in parts) - rating["score"]) < 1e-9,
            "SUBPART_TOTAL", "Subpart scores must sum to the retained problem score.")


def _ratings(attempt, criterion, ratings):
    _list(ratings, "ratings")
    ids = [_problem_id(r.get("problem_id"), "ratings[].problem_id") for r in ratings]
    answer_ids = {a["problem_id"] for a in attempt["answers"]}
    require(len(ids) == len(set(ids)) and set(ids) == answer_ids and answer_ids <= set(criterion.get("problem_ids", [])), "REVIEW_PROBLEMS", "Review must cover exactly the actual submitted problems under this criterion.")
    result = deepcopy(ratings)
    for rating in result:
        fields(rating, "verdict", "rationale", "score")
        require(rating["verdict"] in {"correct", "incorrect", "partial", "uncertain"}, "INVALID_VERDICT", "Unsupported review judgment.")
        _text(rating["rationale"], "rationale"); _number(rating["score"], "score")
        require(rating["score"] <= criterion["max_scores"][rating["problem_id"]], "SCORE_RANGE", "Score exceeds the frozen criterion.")
        _rating_subparts(criterion, rating)
        help_ = attempt["assistance"][rating["problem_id"]]
        uncertain_help = help_.get("history_unknown") or help_["level"] == "legacy_unknown"
        independent = rating["verdict"] == "correct" and help_["level"] == "none" and not help_["polluted"] and not uncertain_help
        if "independent" in rating and not episode_evidence.rules5(): require(rating["independent"] is independent, "FALSE_INDEPENDENCE", "Helped or polluted work cannot become independent evidence.")
        rating["independent"] = independent
        rating["evidence_class"] = "polluted" if help_["polluted"] else "legacy_uncertain" if uncertain_help else ("independent" if independent else "assisted" if help_["level"] != "none" else "not_yet_correct")
    return result


def _review_record(state, request, p):
    fields(p, "review_id", "attempt_id", "criterion_id", "ratings")
    teacher = _teacher(request); _new(state, "review", p["review_id"])
    attempt = get(state, "attempt", p["attempt_id"])
    require(not attempt.get("history_only") and not attempt.get("migration_requires_reconciliation"), "MIGRATION_RECONCILIATION_REQUIRED", "A legacy answer without a frozen criterion cannot be retrospectively regraded.")
    require(not attempt.get("exam_id"), "EXAM_REVIEW_ROUTE", "Use exam.grade for an exam attempt.")
    exercise = _read(state, request, "exercise", attempt["activity_id"])
    if episode_evidence.rules10():
        from .feedback import replaced_members
        retired = {pid for aid, pid in replaced_members(state, exercise) if aid == p['attempt_id']}
        if retired:
            require(not any(rating.get('problem_id') in retired for rating in p['ratings']),
                    'SUBMISSION_REPLACED', 'Review each amended problem only on its complete current draft.')
            attempt['answers'] = [answer for answer in attempt['answers'] if answer['problem_id'] not in retired]
    criterion = get(state, "criterion", p["criterion_id"])
    require(criterion["target_kind"] == "exercise" and criterion["target_id"] == attempt["activity_id"], "CRITERION_TARGET", "Criterion belongs to another exercise.")
    require(attempt.get("criterion_id") == p["criterion_id"], "CRITERION_CHANGED", "Do not regrade an answer under a rubric created after submission.")
    prior = [(i, r) for i, r in _objects(state, "review") if r.get("attempt_id") == p["attempt_id"]]
    if prior:
        fields(p, "supersedes", "correction_reason")
        require(p["supersedes"] in {i for i, _ in prior}, "REVIEW_CORRECTION", "A correction must reference a prior review of this same attempt.")
        require(not any(r.get("supersedes") == p["supersedes"] for _, r in prior), "REVIEW_SUPERSEDED", "Correct only the current review leaf; a historical judgment cannot fork a second effective grade.")
        if episode_evidence.rules5():
            _read(state, request, "review", p["supersedes"])
        _text(p["correction_reason"], "correction_reason")
    data = {"attempt_id": p["attempt_id"], "criterion_id": p["criterion_id"], "ratings": _ratings(attempt, criterion, p["ratings"]), "teacher": teacher}
    _review_vectors(state, p, data)
    if prior: data.update(supersedes=p["supersedes"], correction_reason=p["correction_reason"])
    exercise["review_ids"].append(p["review_id"])
    return [put("review", p["review_id"], data), put("exercise", attempt["activity_id"], exercise)]


def _post_exam_learning_evidence(state, request, exam, ref):
    """Resolve current learning evidence to the original work identity."""
    require(ref.get("kind") in {"review", "checkpoint"}, "REINFORCEMENT_EVIDENCE", "Use actual checkpoint or review evidence.")
    evidence = _read(state, request, ref["kind"], ref["id"])
    require(not evidence.get("history_only") and not evidence.get("migration_requires_reconciliation"), "MIGRATION_RECONCILIATION_REQUIRED", "Unresolved historical evidence cannot establish new learning.")
    require(version(state, ref["kind"], ref["id"]) > version(state, "review", exam["review_id"]), "REINFORCEMENT_EVIDENCE", "Use learning evidence recorded after the examination judgment.")
    identity = (ref["kind"], ref["id"])
    if ref["kind"] == "review":
        require(not any(r.get("supersedes") == ref["id"] for _, r in _objects(state, "review")), "REVIEW_SUPERSEDED", "Consume the current review, preserving historical judgments only as history.")
        identity = ("attempt", evidence["attempt_id"])
        evidence = _read(state, request, "attempt", evidence["attempt_id"])
        require(not evidence.get("history_only") and not evidence.get("migration_requires_reconciliation") and not evidence.get("exam_id"), "REINFORCEMENT_EVIDENCE", "Use actual subsequent learning, not an old answer regraded later or another examination.")
        require(version(state, "attempt", identity[1]) > version(state, "review", exam["review_id"]), "REINFORCEMENT_EVIDENCE", "A new review identity cannot turn pre-exam work into post-exam learning.")
    else:
        require(evidence.get("status") == "confirmed", "REINFORCEMENT_EVIDENCE", "A queued or pending checkpoint is not completed learning evidence.")
    return identity, evidence


def _question(state, request, p, action):
    require(not {"original", "original_check"}.intersection(p), "ORIGINAL_RESERVED",
            "Use a separate authorized message selection for original checks.")
    fields(p, "question_id")
    if action == "question.open":
        fields(p, "activity_id", "text")
        student = require_student(request); _new(state, "question", p["question_id"])
        _course_activity(state, request, p["activity_id"])
        require(student["text"] == p["text"], "QUESTION_ATTRIBUTION", "Retain the question as the student actually expressed it.")
        data = {"activity_id": p["activity_id"], "text": p["text"], "student": student, "status": "open", "answers": []}
        if p.get("block_id") is not None:
            _text(p["block_id"], "block_id")
            data["block_id"] = p["block_id"]
        if p.get("problem_id") is not None:
            exercise = get(state, "exercise", p["activity_id"], False) or {}
            require(p["problem_id"] in exercise.get("problems", {}), "PROBLEM_MISSING", "A question's problem must belong to this exercise.")
            data["problem_id"] = p["problem_id"]
        return [put("question", p["question_id"], data)]
    q = _read(state, request, "question", p["question_id"])
    require(q["status"] != "merged", "QUESTION_MERGED", "Use the retained canonical question identity.")
    if action == "question.merge":
        fields(p, "into_question_id", "reason")
        student = _student_choice(request, {"合并疑问", "merge questions"})
        target = _read(state, request, "question", p["into_question_id"])
        require(p["question_id"] != p["into_question_id"] and q["activity_id"] == target["activity_id"], "QUESTION_MERGE_SCOPE", "Merge distinct questions from the same activity only.")
        require(q["status"] in {"open", "answered"} and target["status"] in {"open", "answered"}, "QUESTION_MERGE_STATE", "A merge cannot silently reopen or confirm a closed question.")
        _text(p["reason"], "merge reason")
        target.setdefault("merged_sources", []).append({"question_id": p["question_id"], "reason": p["reason"], "decision": student})
        q.update(status_before_merge=q["status"], status="merged", merged_into=p["into_question_id"], merge_decision=student)
        # The new combined question still needs an answer and actual closure.
        target["status"] = "open"
        return [put("question", p["question_id"], q), put("question", p["into_question_id"], target)]
    if action == "question.answer":
        fields(p, "answer"); teacher = _teacher(request)
        require(q["status"] != "closed", "QUESTION_CLOSED", "Reopen a question explicitly before answering again.")
        _text(p["answer"], "answer")
        sync = p.get("sync_to_handout", False)
        require(type(sync) is bool, "INVALID_SYNC_FLAG", "sync_to_handout must be a boolean when provided.")
        resolved_block_id = p.get("block_id") if p.get("block_id") is not None else q.get("block_id")
        if p.get("block_id") is not None:
            _text(p["block_id"], "block_id")
        answer_entry = {"text": p["answer"], "teacher": teacher}
        if sync:
            answer_entry["sync_to_handout"] = True
            if resolved_block_id:
                answer_entry["block_id"] = resolved_block_id
        elif p.get("block_id") is not None:
            answer_entry["block_id"] = resolved_block_id
        q["answers"].append(answer_entry); q["status"] = "answered"
    elif action == "question.close":
        student = _student_choice(request, {"明白了", "问题已解决", "理解了", "resolved", "close", "understood"})
        require(q["status"] == "answered", "QUESTION_NOT_ANSWERED", "An answer must precede confirmed closure.")
        q.update(status="closed", closed_by=student)
    elif action == "question.reopen":
        student = require_student(request)
        require(q["status"] == "closed", "QUESTION_NOT_CLOSED", "Only a closed question can be reopened.")
        q.update(status="open"); q.setdefault("reopenings", []).append(student)
    effects = [put("question", p["question_id"], q)]
    if action == "question.close":
        cursor = _cursor(state, request, q["activity_id"])
        if cursor.get("waiting_for") in OPEN_GATES and cursor.get("block_id"):
            block_id = cursor["block_id"]
            block = _read(state, request, "block", block_id)
            cursor_before, block_before = deepcopy(cursor), deepcopy(block)
            counted = [i for i, _ in _unclosed_questions(state, q["activity_id"], gate=True)]
            if counted == [p["question_id"]] and _gate_facts(cursor, block)[2]:
                block["feelings"].append({"student": q["closed_by"], "disposition": "clear", "after_judgments": len(block["judgments"]), "via": "question.close"})
            _gate_settle(state, cursor, block, q["activity_id"], (p["question_id"],))
            if block != block_before:
                effects.append(put("block", block_id, block))
            if cursor != cursor_before:
                effects.append(put("cursor", q["activity_id"], cursor))
    return effects


def _learning_structure(state, request, p, action):
    fields(p, "course_id"); _read(state, request, "course", p["course_id"])
    if action == "learning_structure.configure":
        fields(p, "segments")
        student = require_student(request)
        segments = _list(p["segments"], "named course segments")
        ids = [s["segment_id"] for s in segments]
        require(len(ids) == len(set(ids)), "SEGMENT_IDENTITY", "Named course segments have stable distinct identities.")
        for segment in segments:
            fields(segment, "segment_id", "title", "checkpoint_ids", "knowledge_keys")
            _text(segment["title"], "segment title"); _list(segment["knowledge_keys"], "planned knowledge keys")
            for ident in _list(segment["checkpoint_ids"], "segment checkpoint references"):
                cp = _read(state, request, "checkpoint", ident)
                activity, _ = _course_activity(state, request, cp["activity_id"])
                require(activity["course_id"] == p["course_id"], "SEGMENT_COURSE", "Plan checkpoints belong to this course.")
        old = _read(state, request, "learning_structure", p["course_id"], False)
        if old:
            require({x["segment_id"] for x in old["segments"]} <= set(ids), "SEGMENT_REMOVAL", "Retain the named structure history; do not erase completed or pending segments.")
            new = {x["segment_id"]: x for x in segments}
            for segment in old["segments"]:
                if get(state, "learning_segment", p["course_id"]+"/"+segment["segment_id"], False):
                    require(new[segment["segment_id"]] == segment, "SEGMENT_COMPLETED", "A completed segment's meaning and evidence binding are frozen.")
        result = {"course_id": p["course_id"], "segments": deepcopy(segments), "student_confirmation": student,
                  "plan_reference": deepcopy(p.get("plan_reference"))}
        if episode_evidence.rules5():
            basis = p.get("progress_basis")
            old_basis = old.get("progress_basis") if old else None
            history = deepcopy(old.get("progress_basis_history", [])) if old else []
            if "progress_basis" in p:
                require(isinstance(basis, dict) and set(basis) == {"scope", "unit", "segment_ids", "reason"}
                        and basis["scope"] == "whole_course" and basis["unit"] == "segment",
                        "EPISODE_REF_INVALID", "Confirm an explicit whole-course segment basis.")
                declared = _list(basis["segment_ids"], "progress segment IDs")
                require(all(isinstance(item, str) and item for item in declared) and len(declared) == len(ids)
                        and set(declared) == set(ids), "EPISODE_REF_MISMATCH", "The frozen denominator must be exactly the full named structure.")
                _text(basis["reason"], "progress basis reason")
                result["progress_basis"] = {**deepcopy(basis), "segment_ids": ids,
                                            "structure_version": state["revision"] + 1,
                                            "segments_sha256": episode_evidence.digest(segments),
                                            "student_confirmation": deepcopy(student)}
            elif old_basis and old.get("segments") == segments:
                result["progress_basis"] = deepcopy(old_basis)
            if old_basis and result.get("progress_basis") != old_basis:
                history.append({**deepcopy(old_basis), "superseded_at_version": state["revision"] + 1})
            if history:
                result["progress_basis_history"] = history
        return [put("learning_structure", p["course_id"], result)]
    fields(p, "segment_id", "completed_at"); _teacher(request); _timestamp(p["completed_at"])
    identity = p["course_id"]+"/"+p["segment_id"]; _new(state, "learning_segment", identity)
    structure = _read(state, request, "learning_structure", p["course_id"])
    matches = [s for s in structure["segments"] if s["segment_id"] == p["segment_id"]]
    require(len(matches) == 1, "SEGMENT_MISSING", "Complete an existing named plan segment.")
    segment = matches[0]
    for ident in segment["checkpoint_ids"]:
        cp = _read(state, request, "checkpoint", ident)
        require(cp["status"] == "confirmed", "SEGMENT_INCOMPLETE", "Every mapped checkpoint needs actual confirmation.")
    return [put("learning_segment", identity, {**deepcopy(segment), "course_id": p["course_id"], "structure_version": version(state, "learning_structure", p["course_id"]), "completed_at": p["completed_at"], "actor": deepcopy(request["actor"])})]


def _exam_parameters(state, request):
    profile = _read(state, request, "student", "current")
    supplied = profile.get("exam_parameters", {})
    require(isinstance(supplied, dict), "EXAM_PARAMETERS", "Student examination parameters must be an object.")
    params = {"countries": ["CN", "JP", "SG", "GB", "FR", "CH", "US"], "max_subject_rank": 30, "min_source_year": 2018,
              "time_multipliers": {"quiz": 2, "final": 1.2, "retake1": 1.5, "retake2": 1.5}, "pass_percent": {"quiz": 60, "final": 60, "retake1": 60, "retake2": 50}, "review_units": 2, "paper_weight": .7}
    require(set(supplied) <= set(params), "EXAM_PARAMETERS", "Unknown examination parameters are not silently interpreted.")
    for name, value in supplied.items():
        if name in {"time_multipliers", "pass_percent"}:
            require(isinstance(value, dict) and set(value) <= set(params[name]), "EXAM_PARAMETERS", "Unknown examination stage parameters.")
            params[name].update(value)
        else: params[name] = deepcopy(value)
    _list(params["countries"], "source countries")
    require(all(isinstance(x, str) and len(x) == 2 for x in params["countries"]), "EXAM_PARAMETERS", "Countries use explicit ISO alpha-2 identifiers.")
    require(type(params["max_subject_rank"]) is int and params["max_subject_rank"] > 0 and type(params["min_source_year"]) is int, "EXAM_PARAMETERS", "Source year/ranking parameters must be integers.")
    require(type(params["review_units"]) is int and params["review_units"] in {0, 1, 2}, "EXAM_PARAMETERS", "Choose zero, one or two review units.")
    for value in params["time_multipliers"].values(): _number(value, "time multiplier", .01)
    for value in params["pass_percent"].values():
        _number(value, "pass percentage"); require(value <= 100, "EXAM_PARAMETERS", "Pass percentage is at most 100.")
    _number(params["paper_weight"], "paper weight"); require(params["paper_weight"] <= 1, "EXAM_PARAMETERS", "Paper weight is at most one.")
    return params


def _exam_clock(state, request, group_id, course_id, as_of, claimed_cycle=None):
    """Derive triggers from authoritative learning records, never a caller's cycle."""
    # The clock depends on this group's actual calendar. A legacy summary
    # flag about capacity or closing thresholds does not invalidate that data.
    group = get(state, "group", group_id)
    require(request.get("expected", {}).get(key("group", group_id)) == version(state, "group", group_id),
            "STALE_OBJECT", f"Expected current version of group/{group_id}")
    require(group.get("status") == "active" and course_id in group.get("members", []), "EXAM_GROUP", "Use an active group containing the course.")
    result = _clock(state, group, as_of, lambda kind, ident: _read(state, request, kind, ident))
    if claimed_cycle is not None:
        require(type(claimed_cycle) is int and claimed_cycle == result["cycle"], "EXAM_CYCLE_MISMATCH", "The supplied cycle differs from actual learning progress.")
    return result, group


def _clock(state, group, as_of, read):
    """The group's examination clock from its calendar and actual learning dates; `read` records each dependency."""
    now = _timestamp(as_of)
    cutoff = student_learning_day(state, now)
    calendar = group.get("calendar", {})
    if group.get("container_mode") == "progress":
        interval = calendar.get("exam_keystones_per_bank_build")
        require(type(interval) is int and interval > 0, "EXAM_CALENDAR_PENDING", "Configure the explicit progress bank interval.")
        completed = len(set(group.get("completed_keystone_ids", [])))
        cycle = completed // interval
        result = {"mode": "progress", "cycle": cycle, "completed_keystones": completed, "bank_interval": interval, "as_of": as_of}
    else:
        require(group.get("container_mode") == "schedule", "EXAM_CALENDAR_PENDING", "Declare the examination container mode.")
        anchor = calendar.get("cycle_anchor_learning_day")
        length = calendar.get("cycle_length_learning_days")
        require(isinstance(anchor, str) and type(length) is int and length > 0, "EXAM_CALENDAR_PENDING", "Configure the recorded cycle anchor and learning-date count; do not infer them.")
        try: require(datetime.strptime(anchor, "%Y-%m-%d").date().isoformat() == anchor, "EXAM_CALENDAR_PENDING", "Invalid learning-day anchor.")
        except ValueError as exc: raise DomainError("EXAM_CALENDAR_PENDING", "Invalid learning-day anchor.") from exc
        spans = _objects(state, "timespan")
        replaced = {x["corrects"] for _, x in spans if x.get("corrects")}
        activities = {i: a for i, a in _objects(state, "activity")}
        actual = []
        for sid, span in spans:
            if sid in replaced or span.get("quality") == "unknown" or not span.get("learning_day"): continue
            activity = activities.get(span.get("activity_id"), {})
            day = span["learning_day"]
            if activity.get("course_id") in group["members"] and anchor <= day <= cutoff:
                read("timespan", sid); read("activity", span["activity_id"])
                actual.append((sid, day))
        days = sorted({day for _, day in actual})
        require(bool(days), "EXAM_CALENDAR_PENDING", "No actual learning date exists after the recorded anchor.")
        cycle = (len(days)-1)//length+1
        result = {"mode": "schedule", "cycle": cycle, "cycle_length_learning_days": length, "learning_date_in_cycle": (len(days)-1)%length+1, "learning_dates": days, "timespan_ids": sorted(sid for sid, _ in actual), "anchor": anchor, "as_of": as_of}
    return result


CALENDAR_RULE = ("Read-only. Mention a due examination step once at each class start in this activity; when the calendar is pending, "
                 "mention it once at the class where this notice first appears and ask the learner for the missing item, then only list it here. "
                 "Never open an examination or set the anchor without the learner.")


def _cycles(value):
    """Agreed cycle numbers; an undecided value (TBD) or anything else is no cycle."""
    return sorted(c for c in value if type(c) is int and c > 0) if isinstance(value, list) else []


def _positive(value, default=None):
    return value if type(value) is int and value > 0 else default


def inventory_check_cycle(calendar):
    """The cycle whose end checks the assessment pool (DEV13c-2 ◆d): the first quiz cycle after the second-to-last bank
    build cycle (cycle 9 for builds 2/5/8/11 and quizzes 3/6/9/12), unless the calendar names one."""
    builds = _cycles(calendar.get("exam_bank_build_cycles"))
    if _positive(calendar.get("exam_inventory_check_cycle")):
        return min([calendar["exam_inventory_check_cycle"]] + builds[-1:])
    if len(builds) < 2:
        return None
    later = [c for c in _cycles(calendar.get("exam_quiz_cycles")) if c > builds[-2]]
    return later[0] if later else builds[-2] + 1


def _inventory(state, gid, group, trigger):
    """Assessment-pool shortfalls of the group's still-building banks once the check cycle has ended; an empty bank
    passes. A paper with an exposed question cannot be examined, so it does not count."""
    calendar = group.get("calendar", {})
    check_cycle = inventory_check_cycle(calendar)
    threshold = _positive(calendar.get("exam_inventory_min_papers"), 4)
    if trigger.get("mode") != "schedule" or check_cycle is None:
        return []
    ended = trigger["cycle"] > check_cycle or (trigger["cycle"] == check_cycle and trigger["learning_date_in_cycle"] == trigger["cycle_length_learning_days"])
    if not ended:
        return []
    warnings = []
    for bid, bank in _objects(state, "exam_bank"):
        if bank.get("course_id") not in group.get("members", []) or not bank.get("papers") or bank.get("status") != "building":
            continue
        used = set(bank.get("used_papers", []))
        used |= {bank["problems"][e["problem_id"]]["paper_id"] for e in bank.get("exposures", []) if e.get("problem_id") in bank.get("problems", {})}
        count = sum(1 for pid, paper in bank["papers"].items() if paper.get("pool") == "assessment" and pid not in used)
        if count < threshold:
            warnings.append({"group_id": gid, "bank_id": bid, "course_id": bank["course_id"], "assessment_papers": count,
                             "threshold": threshold, "check_cycle": check_cycle})
    return warnings


def exam_inventory_warnings(state, as_of):
    """Read-only (DEV13c-2 T5-d): assessment pools below the threshold at the end of each active group's check cycle."""
    warnings = []
    for gid, group in _objects(state, "group"):
        if group.get("status") != "active":
            continue
        try:
            trigger = _clock(state, group, as_of, lambda kind, ident: None)
        except DomainError:
            continue
        warnings += _inventory(state, gid, group, trigger)
    return warnings


def exam_calendar(state, course_id, as_of=None):
    """Read-only (DEV13c-2 T5-b): where each active group holding the course stands in its examination calendar.

    Due steps: a bank build on the last learning date of an agreed build cycle (or at a progress interval), a quiz on
    reaching an agreed quiz cycle (or interval), the final from its cycle (or when every keystone is complete); a step
    already recorded is not due. A missing anchor, mode or learning date is reported and never guessed."""
    as_of = as_of or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    rows = []
    for gid, group in sorted(_objects(state, "group")):
        if group.get("status") != "active" or course_id not in group.get("members", []):
            continue
        calendar = group.get("calendar", {})
        row = {"group_id": gid, "mode": group.get("container_mode"), "rule": CALENDAR_RULE}
        missing = []
        if group.get("container_mode") not in ("schedule", "progress"):
            missing.append("container_mode")
        elif group["container_mode"] == "schedule":
            anchor = calendar.get("cycle_anchor_learning_day")
            try:
                valid = isinstance(anchor, str) and datetime.strptime(anchor, "%Y-%m-%d").date().isoformat() == anchor
            except ValueError:
                valid = False
            if not valid:
                missing.append("cycle_anchor_learning_day")
            if not (type(calendar.get("cycle_length_learning_days")) is int and calendar["cycle_length_learning_days"] > 0):
                missing.append("cycle_length_learning_days")
        elif not (type(calendar.get("exam_keystones_per_bank_build")) is int and calendar["exam_keystones_per_bank_build"] > 0):
            missing.append("exam_keystones_per_bank_build")
        reason = None
        if not missing:
            try:
                trigger = _clock(state, group, as_of, lambda kind, ident: None)
            except DomainError as exc:
                missing.append("learning_dates" if exc.code == "EXAM_CALENDAR_PENDING" else exc.code)
                reason = exc.message
        if missing:
            row.update(status="calendar_pending", missing=missing)
            if reason:
                row["reason"] = reason
            rows.append(row)
            continue
        # A bank and its selections belong to one course: another member's bank or sitting does not settle this one.
        banks = {bid: b for bid, b in _objects(state, "exam_bank") if b.get("course_id") == course_id}
        built = {x.get("cycle") for b in banks.values() for x in b.get("batches", []) if x.get("group_id") == gid}
        selections = [s for _, s in _objects(state, "exam_selection") if s.get("group_id") == gid and s.get("bank_id") in banks]
        taken = {(s.get("exam_type"), (s.get("trigger") or {}).get("cycle")) for s in selections}
        cycle = trigger["cycle"]
        due = []
        if trigger["mode"] == "schedule":
            builds = _cycles(calendar.get("exam_bank_build_cycles"))
            quizzes = _cycles(calendar.get("exam_quiz_cycles"))
            final = _positive(calendar.get("exam_final_cycle"))
            if cycle in builds and cycle not in built and trigger["learning_date_in_cycle"] == trigger["cycle_length_learning_days"]:
                due.append("bank_build")
            if cycle in quizzes and ("quiz", cycle) not in taken:
                due.append("quiz")
            if final and cycle >= final and not any(kind == "final" for kind, _ in taken):
                due.append("final")
            row.update(cycle=cycle, learning_date_in_cycle=trigger["learning_date_in_cycle"], cycle_length_learning_days=trigger["cycle_length_learning_days"],
                       next={"bank_build": min((c for c in builds if c >= cycle and c not in built), default=None),
                             "quiz": min((c for c in quizzes if c >= cycle and ("quiz", c) not in taken), default=None),
                             "final": final})
        else:
            completed = trigger["completed_keystones"]
            per_quiz = _positive(calendar.get("exam_keystones_per_quiz"))
            quizzed = {(s.get("trigger") or {}).get("completed_keystones") for s in selections if s.get("exam_type") == "quiz"}
            if completed and completed % trigger["bank_interval"] == 0 and cycle not in built:
                due.append("bank_build")
            if per_quiz and completed and completed % per_quiz == 0 and completed not in quizzed:
                due.append("quiz")
            owners = group.get("keystone_courses") or {}
            mine = {k for k in group.get("keystone_ids", []) if owners.get(k, course_id) == course_id}
            if mine and mine <= set(group.get("completed_keystone_ids", [])) and not any(kind == "final" for kind, _ in taken):
                due.append("final")
            row.update(completed_keystones=completed, keystones=len(group.get("keystone_ids", [])), bank_interval=trigger["bank_interval"])
        row.update(status="ready", due=due, inventory_warnings=_inventory(state, gid, group, trigger))
        rows.append(row)
    return rows


def _exam_bank(state, request, p, action):
    fields(p, "bank_id")
    teacher = _teacher(request)
    if action in {"exam_bank.register", "exam_bank.import"}:
        fields(p, "group_id", "cycle", "seed", "imported_at", "papers")
        require(type(p["cycle"]) is int and p["cycle"] > 0, "BANK_CYCLE", "A positive library batch cycle is required.")
        params = _exam_parameters(state, request)
        _timestamp(p["imported_at"]); _text(str(p["seed"]), "seed")
        if action == "exam_bank.register":
            fields(p, "course_id"); _new(state, "exam_bank", p["bank_id"])
            _read(state, request, "course", p["course_id"])
            bank = {"course_id": p["course_id"], "papers": {}, "problems": {}, "batches": [], "exposures": [], "used_papers": [], "status": "building"}
        else:
            bank = _read(state, request, "exam_bank", p["bank_id"])
            require(bank["status"] == "building", "BANK_FROZEN", "The assessment pool is frozen; import into a new bank for a new enrollment.")
            require(p["cycle"] > max((x["cycle"] for x in bank["batches"]), default=0), "BANK_CYCLE", "Library batches advance in cycle order.")
        trigger, group = _exam_clock(state, request, p["group_id"], bank["course_id"], p["imported_at"], p["cycle"])
        if trigger["mode"] == "schedule":
            cycles = group["calendar"].get("exam_bank_build_cycles")
            require(isinstance(cycles, list) and cycles and all(type(c) is int and c > 0 for c in cycles), "EXAM_CALENDAR_PENDING", "Configure the agreed examination bank cycles.")
            require(trigger["cycle"] in cycles and trigger["learning_date_in_cycle"] == trigger["cycle_length_learning_days"], "BANK_CYCLE", "Build on the final learning date of an agreed bank cycle.")
        else:
            require(trigger["cycle"] > 0 and trigger["completed_keystones"] % trigger["bank_interval"] == 0, "BANK_PROGRESS_TRIGGER", "Build only at a completed-keystone bank interval.")
        papers = deepcopy(_list(p["papers"], "papers")); paper_ids = [x["paper_id"] for x in papers]
        require(len(paper_ids) == len(set(paper_ids)) and not set(paper_ids) & set(bank["papers"]), "PAPER_IDENTITY", "Paper identities cannot be reused.")
        eligible = []
        for paper in papers:
            fields(paper, "paper_id", "source_id", "school", "country", "year", "language", "ranking_reference", "subject_rank", "level", "total_minutes", "original_question_count", "problems")
            require(type(paper["year"]) is int and paper["year"] >= params["min_source_year"], "EXAM_SOURCE_YEAR", "Use papers admitted by the frozen student source-year parameter.")
            require(paper["country"] in params["countries"] and type(paper["subject_rank"]) is int and 1 <= paper["subject_rank"] <= params["max_subject_rank"], "EXAM_SOURCE_POLICY", "The source must satisfy the student's recorded country/ranking parameters.")
            require(paper["language"] in {"zh", "en"} or paper.get("official_english_or_bilingual") is True, "EXAM_LANGUAGE", "Use an original Chinese/English paper or its official English/bilingual edition; model translation is not an exam source.")
            _text(paper["ranking_reference"], "ranking reference"); _number(paper["total_minutes"], "source duration", 1)
            require(type(paper["original_question_count"]) is int and paper["original_question_count"] > 0, "SOURCE_QUESTION_COUNT", "The original paper question count calibrates timing.")
            source = get(state, "source", paper["source_id"])
            require(source.get("purpose") == "exam_paper" and source["format"] == "pdf" and bank["course_id"] in source["course_ids"], "EXAM_SOURCE_KIND", "An exam needs a distinct original examination PDF, not a textbook exercise.")
            require(not any(get(state, "source", x["source_id"])["content_sha256"] == source["content_sha256"] for x in bank["papers"].values()), "PAPER_SOURCE_REUSE", "One original source cannot acquire fresh pool identity under an alias.")
            for other_id, other in _objects(state, "exam_bank"):
                require(other_id == p["bank_id"] or not any(get(state, "source", x["source_id"])["content_sha256"] == source["content_sha256"] for x in other["papers"].values()), "PAPER_SOURCE_REUSE", "An existing paper must retain its pool and exposure identity.")
            if paper.get("solution_source_id"):
                solution = get(state, "source", paper["solution_source_id"])
                require(solution.get("purpose") == "exam_solution" and solution.get("official") is True and bank["course_id"] in solution["course_ids"], "OFFICIAL_SOLUTION_REQUIRED", "Use the source institution's attributed official solution.")
                eligible.append(paper["paper_id"])
            questions = _list(paper.pop("problems"), "paper problems")
            require(len(questions) <= paper["original_question_count"], "SOURCE_QUESTION_COUNT", "Imported questions cannot exceed the declared original question count.")
            for q in questions:
                fields(q, "problem_id", "page_id", "source_excerpt", "locator", "kind", "nodes", "dependencies", "difficulty_signals")
                _problem_id(q["problem_id"], "papers[].problems[].problem_id")
                require(q["problem_id"] not in bank["problems"], "PROBLEM_IDENTITY", "Question identities cannot be reused.")
                page = _page_current(state, request, q["page_id"])
                require(page["source_id"] == paper["source_id"] and bool(q["source_excerpt"]) and q["source_excerpt"] in page["verified_text"], "EXAM_PROBLEM_SOURCE", "Keep exact original question references.")
                require(q["kind"] in {"proof", "calculation", "other"}, "EXAM_PROBLEM_KIND", "Identify proof, calculation or other.")
                _list(q["nodes"], "nodes"); _list(q["dependencies"], "dependencies", False)
                signals = q["difficulty_signals"]
                require(isinstance(signals, list) and len(signals) == 3 and all(type(x) is int and x in {0, 1, 2} for x in signals), "DIFFICULTY_SIGNALS", "Freeze three difficulty signals (0 foundation, 1 standard, 2 honors).")
                if paper.get("solution_source_id"):
                    fields(q, "solution_page_id", "solution_locator")
                    require(_page_current(state, request, q["solution_page_id"])["source_id"] == paper["solution_source_id"], "OFFICIAL_SOLUTION_REQUIRED", "Answer location must point into the official solution.")
                q.update(paper_id=paper["paper_id"], difficulty=sorted(signals)[1], imported_cycle=p["cycle"])
                bank["problems"][q["problem_id"]] = q
            paper.update(imported_cycle=p["cycle"], imported_at=p["imported_at"], provenance=teacher)
            bank["papers"][paper["paper_id"]] = paper
        random.Random(str(p["seed"])).shuffle(eligible)
        assessment = set(eligible[:int(len(eligible)*0.3+0.5)])
        for pid in paper_ids:
            bank["papers"][pid]["pool"] = "assessment" if pid in assessment else "practice"
            bank["papers"][pid]["initial_pool"] = bank["papers"][pid]["pool"]
        bank["batches"].append({"cycle": p["cycle"], "seed": str(p["seed"]), "paper_ids": paper_ids, "imported_at": p["imported_at"], "parameters": params, "group_id": p["group_id"], "trigger": trigger})
        return [put("exam_bank", p["bank_id"], bank)]
    bank = _read(state, request, "exam_bank", p["bank_id"])
    if action == "exam_bank.freeze":
        fields(p, "cycle", "group_id", "as_of")
        trigger, group = _exam_clock(state, request, p["group_id"], bank["course_id"], p["as_of"], p["cycle"])
        cycles = group["calendar"].get("exam_bank_build_cycles")
        require((trigger["mode"] == "schedule" and isinstance(cycles, list) and cycles and trigger["cycle"] > max(cycles)) or (trigger["mode"] == "progress" and set(group["completed_keystone_ids"]) == set(group["keystone_ids"])), "FREEZE_CYCLE", "Freeze after the last agreed bank cycle or after all progress-mode keystones.")
        require(bank["status"] == "building", "BANK_FROZEN", "Pool is already frozen.")
        bank.update(status="frozen", frozen_cycle=p["cycle"], frozen_by=teacher, freeze_trigger=trigger)
    else:
        fields(p, "problem_id", "reason", "reference")
        require(p["problem_id"] in bank["problems"], "PROBLEM_MISSING", "Unknown bank problem.")
        bank["exposures"].append({"problem_id": p["problem_id"], "reason": p["reason"], "reference": p["reference"], "actor": teacher})
    return [put("exam_bank", p["bank_id"], bank)]


PROCESS_CAUSES = ("capacity_shortfall", "cycle_break", "review_unit_not_done", "bank_shortfall")
# Records a process cause can cite: learning time, the group calendar and capacity, sittings and selections, review units, banks.
PROCESS_EVIDENCE_KINDS = {"timespan", "group", "group_assessment", "group_triage", "exam", "exam_selection", "exam_bank", "review", "attempt",
                          "checkpoint", "exam_reinforcement"}


def _process_causes(state, request, p):
    """Process-layer causes of a result below the line (DEV13c-2 T5-c): only the four process kinds, each citing actual
    records; or none, with the teacher's reason (◆c). Outside causes (luck, difficulty, the model) have no kind."""
    require("process_causes" in p, "PROCESS_ATTRIBUTION_REQUIRED",
            "Below the line: name the process-layer causes (" + ", ".join(PROCESS_CAUSES) + ") with their records, or none with process_causes_none.")
    causes = _list(p["process_causes"], "process_causes", False)
    if not causes:
        fields(p, "process_causes_none")
        _text(p["process_causes_none"], "process_causes_none")
        return {"causes": [], "none_reason": p["process_causes_none"], "teacher": deepcopy(request["actor"])}
    require("process_causes_none" not in p, "PROCESS_CAUSE", "Name process causes or state there are none, not both.")
    recorded = []
    for cause in causes:
        require(isinstance(cause, dict) and cause.get("cause") in PROCESS_CAUSES, "PROCESS_CAUSE",
                "A process cause is one of " + ", ".join(PROCESS_CAUSES) + "; outside causes are not recorded.")
        refs = cause.get("evidence_refs")
        require(isinstance(refs, list) and refs and all(isinstance(r, dict) and r.get("kind") in PROCESS_EVIDENCE_KINDS
                                                        and get(state, r["kind"], r.get("id"), False) is not None for r in refs),
                "PROCESS_CAUSE", "Each process cause cites actual records: " + ", ".join(sorted(PROCESS_EVIDENCE_KINDS)) + ".")
        _text(cause.get("note", ""), "process cause note")
        recorded.append({"cause": cause["cause"], "note": cause["note"],
                         "evidence_refs": [{"kind": r["kind"], "id": r["id"], "version": version(state, r["kind"], r["id"])} for r in refs]})
    return {"causes": recorded, "teacher": deepcopy(request["actor"])}


def _exam_scope(state, request, bank, group_id, exam_type):
    # Validate the exact scope below; unrelated migration summaries do not
    # override a subsequently configured, version-bound examination scope.
    group = get(state, "group", group_id)
    require(request.get("expected", {}).get(key("group", group_id)) == version(state, "group", group_id),
            "STALE_OBJECT", f"Expected current version of group/{group_id}")
    require(group.get("status") == "active" and bank["course_id"] in group["members"], "EXAM_GROUP", "Use the actual active course group.")
    # ◆g: with recorded owners, a course's keystones are its own and the unowned ones.
    owners = group.get("keystone_courses") or {}
    mine = [k for k in group.get("keystone_ids") or [] if owners.get(k, bank["course_id"]) == bank["course_id"]]
    if (group.get("container_mode") == "schedule" and not group.get("keystone_ids")) or (group.get("keystone_ids") and not mine):
        # A schedule container without keystones (G1 ruling on B3-62), or a course owning none of the group's keystones
        # (◆h), uses confirmed course records. Preserve the
        # granularity of actual confirmed course records, never parent mastery
        # inferred from a child or knowledge inferred from a bank's questions.
        course_id = bank["course_id"]
        activities = dict(_objects(state, "activity"))
        checkpoints = {}
        for ident, checkpoint in _objects(state, "checkpoint"):
            activity = activities.get(checkpoint.get("activity_id"))
            owner = checkpoint.get("course_id") or (activity or {}).get("course_id")
            completed_reference = any(segment.get("course_id") == course_id and ident in segment.get("checkpoint_ids", [])
                                      for _, segment in _objects(state, "learning_segment"))
            confirmed = checkpoint.get("status") == "confirmed" or checkpoint.get("status") == "archived" and (checkpoint.get("was_confirmed") or completed_reference)
            if owner != course_id or not confirmed:
                continue
            if activity:
                require(activity["course_id"] == course_id, "EXAM_SCOPE_COURSE", "Confirmed scope and activity must belong to the examined course.")
                _read(state, request, "activity", checkpoint["activity_id"])
            checkpoints[ident] = _read(state, request, "checkpoint", ident)
        nodes = set(checkpoints)
        segment_refs = []
        structure = None
        for ident, segment in _objects(state, "learning_segment"):
            if segment.get("course_id") != course_id:
                continue
            segment = _read(state, request, "learning_segment", ident)
            if structure is None:
                structure = _read(state, request, "learning_structure", course_id)
            planned = next((item for item in structure["segments"] if item["segment_id"] == segment["segment_id"]), None)
            require(planned is not None and all(segment.get(field) == planned[field] for field in ("checkpoint_ids", "knowledge_keys")),
                    "EXAM_SCOPE_SEGMENT", "Completed segment must retain its actual course mapping.")
            require(bool(segment["checkpoint_ids"]) and set(segment["checkpoint_ids"]) <= set(checkpoints),
                    "EXAM_SCOPE_SEGMENT", "Every completed-segment checkpoint must retain its actual confirmed learning history for this course.")
            nodes.difference_update(segment["checkpoint_ids"])
            nodes.update(segment["knowledge_keys"])
            segment_refs.append({"id": ident, "version": version(state, "learning_segment", ident)})
        require(bool(nodes), "EMPTY_EXAM_SCOPE", "The course has no recorded confirmed learning scope.")
        snapshot = {"container_mode": group.get("container_mode"), "course_id": course_id, "learned_node_ids": sorted(nodes),
                    "checkpoint_refs": [{"id": ident, "version": version(state, "checkpoint", ident)} for ident in sorted(checkpoints)],
                    "segment_refs": sorted(segment_refs, key=lambda item: item["id"]),
                    "structure_version": version(state, "learning_structure", course_id) if structure else None}
        return snapshot, nodes
    fields(group, "container_mode", "keystone_ids", "completed_keystone_ids", "keystone_total_frozen", "keystone_change_log")
    require(type(group.get("keystone_total_initial")) is int, "KEYSTONE_RECONCILIATION", "The original scope anchor is unknown; reconcile migration instead of inferring it.")
    ids = group["keystone_ids"]; done = group["completed_keystone_ids"]
    require(group["container_mode"] in {"schedule", "progress"} and len(ids) == len(set(ids)) and set(done) <= set(ids), "EXAM_SCOPE", "Malformed authoritative group scope.")
    ledger = group.get("keystone_scope_ledger", [])
    require(group["keystone_total_frozen"] == len(ids)+sum(len(x["removed"]) for x in ledger), "KEYSTONE_RECONCILIATION", "The retained anchor equals current keystones plus explicitly transferred removals; additions are already included in that anchor.")
    require(group["keystone_total_initial"]+sum(x["delta"] for x in group["keystone_change_log"])+sum(len(x["added"]) for x in ledger) == group["keystone_total_frozen"], "KEYSTONE_RECONCILIATION", "Replay the initial anchor and every explicit scope addition.")
    # ◆g (DEV13c-2): the course's scope takes its own and unowned keystones; reconciliation stays group-wide.
    if exam_type != "quiz" and group["container_mode"] == "progress":
        require(set(mine) <= set(done), "EXAM_PROGRESS_GATE", "Progress mode requires every frozen current keystone of this course before a final examination.")
    required = [k for k in (done if group["container_mode"] == "schedule" or exam_type == "quiz" else ids) if k in mine]
    require(bool(required), "EMPTY_EXAM_SCOPE", "The group has no completed examination scope.")
    snapshot = {k: deepcopy(group[k]) for k in ("container_mode", "keystone_ids", "completed_keystone_ids", "keystone_total_initial", "keystone_total_frozen", "keystone_change_log")}
    snapshot["keystone_scope_ledger"] = deepcopy(ledger)
    if owners:
        snapshot["course_keystone_ids"] = sorted(mine)
    return snapshot, set(required)


def _selection(state, request, p):
    fields(p, "selection_id", "bank_id", "group_id", "exam_type", "cycle", "seed", "as_of")
    _teacher(request); _new(state, "exam_selection", p["selection_id"])
    bank = _read(state, request, "exam_bank", p["bank_id"])
    params = _exam_parameters(state, request)
    require(p["exam_type"] in {"quiz", "final", "retake1", "retake2"}, "EXAM_TYPE", "Unknown examination stage.")
    trigger, group = _exam_clock(state, request, p["group_id"], bank["course_id"], p["as_of"], p["cycle"])
    if trigger["mode"] == "schedule":
        if p["exam_type"] == "quiz": require(trigger["cycle"] in group["calendar"].get("exam_quiz_cycles", []), "EXAM_SCHEDULE", "A quiz belongs to an explicitly configured quiz cycle.")
        elif p["exam_type"] == "final":
            final_cycle = group.get("calendar", {}).get("exam_final_cycle")
            require(type(final_cycle) is int and trigger["cycle"] >= final_cycle, "EXAM_CALENDAR_PENDING", "Reach the explicitly configured final calendar node.")
    elif p["exam_type"] == "quiz":
        interval = group.get("calendar", {}).get("exam_keystones_per_quiz")
        require(type(interval) is int and interval > 0 and trigger["completed_keystones"] > 0 and trigger["completed_keystones"] % interval == 0, "EXAM_PROGRESS_TRIGGER", "A quiz needs its actual completed-keystone interval.")
    if p["exam_type"] != "quiz": require(bank["status"] == "frozen", "BANK_NOT_FROZEN", "Freeze the assessment pool before final or retake selection.")
    if p["exam_type"] == "final":
        # After a final failure the learner first chooses a retake, and the retake's final uses a newly built pool (B3-70).
        failed = [(eid, exam) for eid, exam in _objects(state, "exam") if exam.get("settlement") == "failed_final"
                  and (get(state, "activity", exam["activity_id"], False) or {}).get("course_id") == bank["course_id"]]
        retaken = {c["after_exam_id"] for c in (get(state, "course", bank["course_id"], False) or {}).get("retake_cycles", [])}
        require(all(eid in retaken for eid, _ in failed), "RETAKE_REQUIRED", "After a final failure the learner chooses a retake before a new final.")
        require(not any(exam.get("bank_id") == p["bank_id"] for _, exam in failed), "BANK_REUSED", "A retake's final uses a newly built assessment pool.")
    snapshot, nodes = _exam_scope(state, request, bank, p["group_id"], p["exam_type"])
    required_pool = "practice" if p["exam_type"] == "quiz" else "assessment"
    exposed = {x["problem_id"] for x in bank["exposures"]}; rejected = {}; eligible = []
    exposed_papers = {bank["problems"][pid]["paper_id"] for pid in exposed}
    used_questions = {pid for _, exam in _objects(state, "exam") if exam.get("bank_id") == p["bank_id"] for pid in exam["problem_ids"]}
    for pid, question in bank["problems"].items():
        paper = bank["papers"][question["paper_id"]]; reasons = []
        if paper["pool"] != required_pool: reasons.append("wrong_pool")
        if paper["imported_cycle"] >= p["cycle"]: reasons.append("not_cooled")
        if not paper.get("solution_source_id"): reasons.append("no_official_solution")
        if not set(question["nodes"]) <= nodes: reasons.append("untaught_node")
        if not set(question["dependencies"]) <= nodes: reasons.append("untaught_dependency")
        if pid in exposed or pid in used_questions or question["paper_id"] in exposed_papers or question["paper_id"] in bank["used_papers"]: reasons.append("exposed_or_used")
        if reasons: rejected[pid] = reasons
        else:
            _page_current(state, request, question["page_id"])
            _page_current(state, request, question["solution_page_id"])
            eligible.append(pid)
    rng = random.Random(str(p["seed"])); rng.shuffle(eligible)
    if p["exam_type"] == "quiz":
        require(len(eligible) >= 2, "EXAM_BANK_SHORTAGE", "Fewer than two eligible source questions: postpone and replenish the bank.")
        chosen = eligible[:min(3, len(eligible))]
    else:
        # Deterministic seed order with bounded search. No caller-selected rescue questions.
        chosen = None
        for count in range(8, 11):
            if len(eligible) < count: continue
            for _ in range(3000):
                candidate = rng.sample(eligible, count); qs = [bank["problems"][i] for i in candidate]
                schools = [bank["papers"][q["paper_id"]]["school"] for q in qs]
                countries = {bank["papers"][q["paper_id"]]["country"] for q in qs}
                coverage = set().union(*(set(q["nodes"]) for q in qs))
                if (nodes <= coverage and sum(q["kind"] == "proof" for q in qs) >= math.ceil(count*.6)
                    and sum(q["kind"] == "calculation" for q in qs) <= math.floor(count*.4)
                    and len(set(schools)) >= 3 and len(countries) >= 2 and max(schools.count(x) for x in set(schools)) <= 3
                    and sum(q["difficulty"] == 2 for q in qs) >= math.ceil(count*.5)):
                    chosen = candidate; break
            if chosen: break
        require(chosen is not None, "EXAM_BANK_SHORTAGE", "No compliant seeded selection was found within the disclosed 3000 trials per size; replenish or try another public seed without relaxing constraints.")
    multiplier = params["time_multipliers"][p["exam_type"]]
    duration = sum(bank["papers"][bank["problems"][i]["paper_id"]]["total_minutes"] / bank["papers"][bank["problems"][i]["paper_id"]]["original_question_count"] for i in chosen) * multiplier
    data = {k: deepcopy(p[k]) for k in ("bank_id", "group_id", "exam_type", "cycle", "seed")}
    course = _read(state, request, "course", bank["course_id"])
    data.update(problem_ids=chosen, rejected=rejected, scope_snapshot=snapshot, trigger=trigger, parameters=params, process_criterion_id=course.get("process_criterion_id"), deferred_node_ids=sorted(set(snapshot.get("course_keystone_ids", snapshot.get("keystone_ids", [])))-nodes), duration_minutes=duration,
                source_references=[{k: bank["problems"][i].get(k) for k in ("paper_id", "page_id", "locator", "solution_page_id", "solution_locator")} for i in chosen], selection_algorithm="python_random_seeded_bounded_v1")
    return [put("exam_selection", p["selection_id"], data)]


def _exam(state, request, p, action):
    fields(p, "exam_id")
    if action == "exam.create":
        fields(p, "activity_id", "selection_id", "criterion_id", "started_at")
        _teacher(request); _new(state, "exam", p["exam_id"])
        selection = get(state, "exam_selection", p["selection_id"])
        bank = _read(state, request, "exam_bank", selection["bank_id"])
        trigger, _ = _exam_clock(state, request, selection["group_id"], bank["course_id"], p["started_at"], selection["cycle"])
        require({k: v for k, v in trigger.items() if k != "as_of"} == {k: v for k, v in selection["trigger"].items() if k != "as_of"}, "EXAM_TRIGGER_CHANGED", "Recorded learning progress changed after selection; select again.")
        activity, course = _course_activity(state, request, p["activity_id"])
        require(activity["course_id"] == bank["course_id"] and activity["status"] == "ongoing" and course["status"] == "ongoing" and not course.get("paused"), "EXAM_ACTIVITY", "The examination needs an ongoing activity in an active course.")
        require(_exam_parameters(state, request) == selection["parameters"] and course.get("process_criterion_id") == selection.get("process_criterion_id"), "EXAM_PARAMETERS_CHANGED", "Parameters or process rubric changed after selection; select again.")
        if selection["exam_type"] != "quiz" and selection["parameters"]["paper_weight"] < 1:
            fields(selection, "process_criterion_id")
            get(state, "criterion", selection["process_criterion_id"])
        snapshot, _ = _exam_scope(state, request, bank, selection["group_id"], selection["exam_type"])
        require(snapshot == selection["scope_snapshot"], "EXAM_SCOPE_CHANGED", "The authoritative scope changed after selection; select again.")
        criterion = get(state, "criterion", p["criterion_id"])
        ids = selection["problem_ids"]
        require(criterion["target_kind"] == "exam_bank" and criterion["target_id"] == selection["bank_id"] and set(ids) <= set(criterion["problem_ids"]) and bool(criterion.get("scoring_points")), "EXAM_CRITERION", "Freeze official scoring points for the independently selected questions before starting.")
        started = _timestamp(p["started_at"])
        selected_papers = {bank["problems"][pid]["paper_id"] for pid in ids}
        exposed_papers = {bank["problems"][x["problem_id"]]["paper_id"] for x in bank["exposures"]}
        require(not selected_papers & (set(bank["used_papers"]) | exposed_papers), "EXAM_EXPOSURE", "A selected paper was used or exposed after selection.")
        require(all(started > _timestamp(bank["papers"][pid]["imported_at"]) for pid in selected_papers), "EXAM_COOLDOWN", "An examination cannot precede its source import.")
        for _, prior in _objects(state, "exam"):
            require(not (prior.get("bank_id") == selection["bank_id"] and set(prior.get("problem_ids", [])) & set(ids)), "EXAM_EXPOSURE", "Already examined questions cannot become a fresh examination.")
        if selection["exam_type"].startswith("retake"):
            fields(p, "previous_exam_id")
            previous = _read(state, request, "exam", p["previous_exam_id"])
            required_stage = "final" if selection["exam_type"] == "retake1" else "retake1"
            require(previous.get("exam_type") == required_stage and previous.get("bank_id") == selection["bank_id"] and previous.get("settlement") == "retake_ready", "RETAKE_GATE", "Settle the preceding failure and finish its review unit before opening the next retake.")
        data = {k: deepcopy(p[k]) for k in ("activity_id", "selection_id", "criterion_id", "started_at")}
        data.update({k: deepcopy(selection[k]) for k in ("bank_id", "group_id", "exam_type", "problem_ids", "duration_minutes", "scope_snapshot", "source_references", "parameters", "process_criterion_id")})
        data["course_id"] = bank["course_id"]
        data.update(status="open", isolated=True, flags={}, reminders=[], previous_exam_id=p.get("previous_exam_id"), opening_statement="考试不为制造痛苦，选择学习的人，应知自身真实。")
        bank["exposures"].extend({"problem_id": pid, "reason": "exam_started", "reference": p["exam_id"], "actor": deepcopy(request["actor"])} for pid in ids)
        return [put("exam", p["exam_id"], data), put("exam_bank", selection["bank_id"], bank)]
    exam = _read(state, request, "exam", p["exam_id"])
    if action in {"exam.reinforcement.configure", "exam.reinforcement.record", "exam.reinforcement.correct"}:
        reinforcement = _read(state, request, "exam_reinforcement", p["exam_id"])
        if action == "exam.reinforcement.configure":
            fields(p, "activity_ids", "purpose")
            student = require_student(request); _text(p["purpose"], "reinforcement purpose")
            require(reinforcement["status"] == "planned", "REINFORCEMENT_STATE", "The reinforcement mapping is already frozen.")
            ids = _list(p["activity_ids"], "reinforcement activities")
            require(len(ids) == len(set(ids)), "REINFORCEMENT_ACTIVITIES", "Do not repeat activity references.")
            for ident in ids:
                activity, _ = _course_activity(state, request, ident)
                require(activity["course_id"] == exam["course_id"], "REINFORCEMENT_COURSE", "Reinforcement stays in the examined course.")
            reinforcement.update(status="active", activity_ids=deepcopy(ids), purpose=p["purpose"], student=student)
        else:
            fields(p, "timespan_id", "evidence_refs"); _teacher(request)
            correcting = action == "exam.reinforcement.correct"
            require(reinforcement["status"] in ({"active", "complete"} if correcting else {"active"}) and exam["status"] == "graded", "REINFORCEMENT_STATE", "Finish the examination and confirm the three-learning-date block first.")
            replaced = {row.get("supersedes") for row in reinforcement["records"]}
            active_records = [row for row in reinforcement["records"] if row["timespan_id"] not in replaced]
            if correcting:
                fields(p, "corrects_timespan_id", "reason")
                _text(p["reason"], "correction reason")
                require(p["corrects_timespan_id"] != p["timespan_id"] and any(row["timespan_id"] == p["corrects_timespan_id"] for row in active_records),
                        "REINFORCEMENT_CORRECTION", "Correct an existing effective reinforcement record with a new time record.")
                active_records = [row for row in active_records if row["timespan_id"] != p["corrects_timespan_id"]]
            effective_dates = [get(state, "timespan", row["timespan_id"])["learning_day"] for row in active_records]
            span = _read(state, request, "timespan", p["timespan_id"])
            require(span["activity_id"] in reinforcement["activity_ids"] and span.get("quality") != "unknown" and bool(span.get("learning_day")), "REINFORCEMENT_TIME", "Use an actual known learning-date record in the agreed activities.")
            require(not any(s.get("corrects") == p["timespan_id"] for _, s in _objects(state, "timespan")), "TIME_SUPERSEDED", "The learning span has been corrected.")
            exam_day = student_learning_day(state, _timestamp(exam["started_at"]))
            require(span["learning_day"] > exam_day and span["learning_day"] not in effective_dates, "REINFORCEMENT_DATE", "Count three distinct learning dates after the examination.")
            refs = _list(p["evidence_refs"], "actual reinforcement evidence")
            used = set()
            for record in active_records:
                prior_span = _read(state, request, "timespan", record["timespan_id"])
                require(not any(s.get("corrects") == record["timespan_id"] for _, s in _objects(state, "timespan")), "TIME_SUPERSEDED", "An earlier reinforcement span was corrected; reconcile it before counting more learning dates.")
                require(prior_span.get("learning_day") in reinforcement["learning_dates"] and prior_span.get("quality") != "unknown", "REINFORCEMENT_DATE", "Prior learning dates must still have their actual current time evidence.")
                for prior_ref in record["evidence_refs"]:
                    identity, _ = _post_exam_learning_evidence(state, request, exam, prior_ref)
                    used.add(identity)
            for ref in refs:
                identity, evidence = _post_exam_learning_evidence(state, request, exam, ref)
                require(identity not in used, "REINFORCEMENT_EVIDENCE", "A corrected review of the same original answer is not new reinforcement learning.")
                used.add(identity)
                require(evidence.get("activity_id") == span["activity_id"], "REINFORCEMENT_EVIDENCE", "The evidence must belong to the timed activity.")
            reinforcement["learning_dates"] = effective_dates + [span["learning_day"]]
            row = {"timespan_id": p["timespan_id"], "evidence_refs": deepcopy(refs), "actor": deepcopy(request["actor"])}
            if correcting:
                row.update(supersedes=p["corrects_timespan_id"], reason=p["reason"])
            reinforcement["records"].append(row)
            reinforcement["status"] = "complete" if len(reinforcement["learning_dates"]) >= 3 else "active"
        return [put("exam_reinforcement", p["exam_id"], reinforcement)]
    if action == "exam.process.record":
        fields(p, "criterion_id", "metrics")
        teacher = _teacher(request)
        require(not exam.get("settlement") and not exam.get("process_assessment"), "PROCESS_ASSESSMENT_STATE", "Preserve one process judgment under the rubric frozen before the exam.")
        require(p["criterion_id"] == exam.get("process_criterion_id"), "CRITERION_CHANGED", "Use the frozen course process rubric.")
        rubric = get(state, "criterion", p["criterion_id"])
        metrics = _list(p["metrics"], "metrics")
        require(len(metrics) == len(rubric["metric_ids"]) and {m["metric_id"] for m in metrics} == set(rubric["metric_ids"]), "PROCESS_METRICS", "Judge every frozen process metric exactly once.")
        for metric in metrics:
            fields(metric, "score", "rationale", "evidence_refs"); _number(metric["score"], "process score")
            require(metric["score"] <= rubric["max_scores"][metric["metric_id"]], "SCORE_RANGE", "Process score exceeds the frozen maximum.")
            for ref in _list(metric["evidence_refs"], "process evidence"):
                require(ref.get("kind") in {"review", "mistake", "checkpoint", "attempt", "completion"}, "PROCESS_EVIDENCE", "Process scoring must cite actual learning evidence.")
                evidence = _read(state, request, ref["kind"], ref["id"])
                if ref["kind"] == "review": evidence = get(state, "attempt", evidence["attempt_id"])
                cid = evidence.get("course_id")
                if not cid and evidence.get("activity_id"): cid = _read(state, request, "activity", evidence["activity_id"])["course_id"]
                require(cid == exam["course_id"], "PROCESS_EVIDENCE", "Process evidence belongs to this course.")
        percentage = sum(m["score"] for m in metrics)/sum(rubric["max_scores"].values())*100
        exam["process_assessment"] = {"criterion_id": p["criterion_id"], "metrics": deepcopy(metrics), "percent": percentage, "teacher": teacher}
        return [put("exam", p["exam_id"], exam)]
    if action == "exam.recover_mistakes":
        fields(p, "roots"); _teacher(request)
        require(exam["status"] == "graded" and not exam.get("settlement"), "EXAM_NOT_GRADED", "Recover actual graded errors before settlement.")
        review = get(state, "review", exam["review_id"])
        failed = {x["problem_id"] for x in review["ratings"] if x["verdict"] in {"incorrect", "partial"} and x["evidence_class"] != "polluted"}
        roots = _list(p["roots"], "roots", False)
        require(len(roots) == len(failed) and {_problem_id(x["problem_id"], "roots[].problem_id") for x in roots} == failed, "EXAM_ERROR_COVERAGE", "Recover each real incorrect/partial problem with its attributed root cause, excluding contamination.")
        working = deepcopy(state); merged = {}; links = {}
        for root in roots:
            fields(root, "mistake_id", "knowledge_key", "root_cause", "problem_id")
            payload = {**root, "review_id": exam["review_id"]}
            action_ = "mistake.recur" if get(working, "mistake", root["mistake_id"], False) else "mistake.record"
            local_request = {**request, "expected": {**request.get("expected", {}), **{name: working["objects"][name]["version"] for name in merged}}}
            effects = retests._mistake(working, local_request, payload, action_)
            for effect in effects:
                name = key(effect["kind"], effect["id"]); old = working["objects"].get(name)
                working["objects"][name] = {"kind": effect["kind"], "id": effect["id"], "version": old["version"] if old else state["revision"], "data": effect["data"]}; merged[name] = effect
            links[root["problem_id"]] = root["mistake_id"]
        exam["mistake_ids"] = links
        return list(merged.values()) + [put("exam", p["exam_id"], exam)]
    if action == "exam.submit":
        fields(p, "attempt_id", "answers", "submitted_at")
        student = require_student(request); _new(state, "attempt", p["attempt_id"])
        require(exam["status"] == "open", "EXAM_NOT_OPEN", "This exam already has a submission.")
        answers = _answers(p["answers"], exam["problem_ids"])
        require({x["problem_id"] for x in answers} == set(exam["problem_ids"]), "EXAM_SUBMISSION_COVERAGE", "Record every exam problem, including explicit blank answers.")
        seconds = (_timestamp(p["submitted_at"])-_timestamp(exam["started_at"])).total_seconds()
        require(seconds >= 0, "INVALID_TIME", "Submission cannot precede the exam start.")
        help_by_id = {pid: {"level": "none", "polluted": False, "evidence": []} for pid in exam["problem_ids"]}
        bank = _read(state, request, "exam_bank", exam["bank_id"])
        for exposure in bank["exposures"]:
            if not (exposure["reason"] == "exam_started" and exposure["reference"] == p["exam_id"]):
                for pid in help_by_id:
                    if bank["problems"][pid]["paper_id"] == bank["problems"][exposure["problem_id"]]["paper_id"]:
                        help_by_id[pid]["polluted"] = True
                        help_by_id[pid]["evidence"].append(exposure)
        for reminder in exam.get("reminders", []):
            if reminder["level"] in {"direction", "reference", "solution"}:
                item = help_by_id[reminder["problem_id"]]; item["level"] = reminder["level"]; item["evidence"].append(reminder)
        attempt = {"activity_id": exam["activity_id"], "exam_id": p["exam_id"], "answers": answers, "student": student, "criterion_id": exam["criterion_id"], "assistance": help_by_id, "hint_gate": "exam_isolation"}
        if episode_evidence.rules5():
            attempt.update(submitted_at=p["submitted_at"], criterion_frozen_before_answer=True)
            for answer in answers:
                if "occurred" in answer:
                    answer["occurred"] = episode_evidence.occurrence(answer["occurred"])
                    if answer["occurred"]["refs"]:
                        episode_evidence._assert_refs(state, answer["occurred"]["refs"], course_id=exam["course_id"])
        exam.update(status="submitted", attempt_id=p["attempt_id"], submitted_at=p["submitted_at"], timed_out=seconds > exam["duration_minutes"]*60)
        return [put("attempt", p["attempt_id"], attempt), put("exam", p["exam_id"], exam)]
    if action == "exam.reminder":
        fields(p, "problem_id", "level", "content", "student_request")
        _teacher(request)
        require(exam["status"] == "open" and p["problem_id"] in exam["problem_ids"], "EXAM_NOT_OPEN", "Reminders belong to an open examination question.")
        require(p["level"] in {"time", "clarification", "direction", "reference", "solution"}, "HINT_LEVEL", "Unknown examination reminder level.")
        decision = p["student_request"]; require(isinstance(decision, dict) and decision.get("role") == "student" and bool(decision.get("text")) and bool(decision.get("source")), "STUDENT_DECISION_REQUIRED", "Retain the attributed original request for an examination reminder.")
        exam["reminders"].append({k: deepcopy(p[k]) for k in ("problem_id", "level", "content", "student_request")})
        exam["reinforcement_required"] = len(exam["reminders"])/len(exam["problem_ids"]) > 1
        effects = [put("exam", p["exam_id"], exam)]
        if exam["reinforcement_required"] and not get(state, "exam_reinforcement", p["exam_id"], False):
            effects.append(put("exam_reinforcement", p["exam_id"], {"exam_id": p["exam_id"], "course_id": exam["course_id"], "status": "planned", "required_learning_dates": 3, "trigger": "mean_reminders_above_one", "learning_dates": [], "records": []}))
        return effects
    if action == "exam.self_assess":
        fields(p, "mapping", "statement")
        student = require_student(request, p["statement"])
        require(exam["status"] == "submitted" and "self_assessment" not in exam, "SELF_ASSESSMENT_STATE", "Record one original self-assessment after actual submission and before teacher judgment.")
        criterion = get(state, "criterion", exam["criterion_id"])
        points = {x["point_id"] for x in criterion["scoring_points"] if x["problem_id"] in exam["problem_ids"]}
        mapping = _list(p["mapping"], "mapping")
        require(len(mapping) == len(points) and {x["point_id"] for x in mapping} == points, "SELF_MAP_COVERAGE", "The student's own mapping must cover every frozen scoring point.")
        for x in mapping:
            require(x.get("judgment") in {"hit", "miss", "equivalent"}, "SELF_MAP_VALUE", "Use hit, miss or equivalent.")
            _text(x.get("answer_reference"), "student answer reference")
        exam["self_assessment"] = {"mapping": deepcopy(mapping), "student": student}
        return [put("exam", p["exam_id"], exam)]
    if action == "exam.flag.confirm":
        fields(p, "point_id", "flag_sha256", "decision", "explanation")
        student = require_student(request)
        require(exam["status"] == "flagged" and p["point_id"] in exam["flags"], "FLAG_STATE", "Only an actual unresolved scoring flag can be signed.")
        flag = exam["flags"][p["point_id"]]
        require(flag["status"] == "pending" and p["flag_sha256"] == digest(flag), "FLAG_CHANGED", "Sign the exact current scoring flag.")
        require(p["decision"] in {"accept", "reject"}, "UNBOUND_DECISION", "Decide whether this explained point earns credit.")
        if p["decision"] == "accept":
            student = _student_choice(request, ("accept", "同意", "认可", "计分"))
        # A rejection is a valid non-authorizing outcome; preserve its actual
        # words, including bare 'no', instead of treating them as missing consent.
        _text(p["explanation"], "discussion explanation")
        flag.update(status="resolved", decision=p["decision"], discussion=p["explanation"], student=student)
        if all(x["status"] == "resolved" for x in exam["flags"].values()): exam["status"] = "submitted"
        return [put("exam", p["exam_id"], exam)]
    if action in {"exam.settle", "exam.review.complete"}:
        _teacher(request)
        require(exam["status"] == "graded", "EXAM_NOT_GRADED", "A settled ledger requires a complete reproducible grade.")
        if action == "exam.review.complete":
            fields(p, "evidence", "student", "student_feeling", "dependency_diagnosis")
            require(exam.get("settlement") == "review_required", "REVIEW_UNIT_STATE", "No review unit is pending.")
            _list(p["evidence"], "review evidence"); _text(p["student_feeling"], "student feeling"); _text(p["dependency_diagnosis"], "dependency diagnosis")
            require_student({**request, "actor": p["student"]}, p["student_feeling"])
            for ref in p["evidence"]:
                _, evidence = _post_exam_learning_evidence(state, request, exam, ref)
                activity, _ = _course_activity(state, request, evidence["activity_id"])
                require(activity["course_id"] == exam["course_id"] and not evidence.get("exam_id"), "REVIEW_UNIT_EVIDENCE", "Use actual learning in this course, not another examination as its own review.")
            exam.update(settlement="retake_ready", review_completion={k: deepcopy(p[k]) for k in ("evidence", "student", "student_feeling", "dependency_diagnosis")})
        else:
            require(not exam.get("settlement"), "EXAM_ALREADY_SETTLED", "A historical settlement is not overwritten.")
            require(exam.get("passed") is not None, "UNCERTAIN_GRADE", "Resolve all scoring uncertainty before settlement.")
            review = get(state, "review", exam["review_id"])
            failed = {x["problem_id"] for x in review["ratings"] if x["verdict"] in {"incorrect", "partial"} and x["evidence_class"] != "polluted"}
            require(failed <= set(exam.get("mistake_ids", {})), "EXAM_ERRORS_UNRECOVERED", "Record knowledge-point root causes for actual errors before settling this ledger.")
            if exam.get("exam_type") != "quiz":
                weight = exam["parameters"]["paper_weight"]
                require(weight == 1 or bool(exam.get("process_assessment")), "PROCESS_ASSESSMENT_REQUIRED", "The final course grade needs its separately evidenced process component.")
                exam["overall_percent"] = exam["paper_percent"]*weight + exam.get("process_assessment", {}).get("percent", 0)*(1-weight)
            exam["settlement"] = "monitoring_only" if exam.get("exam_type") == "quiz" else "settled" if exam["passed"] else "failed_final" if exam.get("exam_type") == "retake2" else "review_required"
            if exam["settlement"] in {"review_required", "failed_final"}:
                exam["process_attribution"] = _process_causes(state, request, p)
            required_units = 1 if exam.get("exam_type") == "final" else 2
            if exam["settlement"] == "review_required" and exam["parameters"]["review_units"] < required_units: exam["settlement"] = "retake_ready"
            exam["next_action"] = {"review_required": "review_unit_1" if exam.get("exam_type") == "final" else "review_unit_2", "failed_final": "choose_retake_or_close_incomplete"}.get(exam["settlement"], "none")
        return [put("exam", p["exam_id"], exam)]
    fields(p, "review_id")
    teacher = _teacher(request); _new(state, "review", p["review_id"])
    correcting = exam["status"] == "graded" and exam.get("uncertain") and not exam.get("settlement")
    require(exam["status"] == "submitted" or correcting, "EXAM_NOT_SUBMITTED", "Grade a submitted exam or resolve an unsettled uncertain grade with a new review.")
    supersedes = exam.get("review_id") if correcting else None
    if correcting:
        fields(p, "correction_reason")
        _text(p["correction_reason"], "correction_reason")
        _read(state, request, "review", supersedes)
    attempt = get(state, "attempt", exam["attempt_id"]); criterion = get(state, "criterion", exam["criterion_id"])
    effects = []
    if exam.get("bank_id"):
        require("self_assessment" in exam, "SELF_ASSESSMENT_REQUIRED", "The student's own scoring-point map must precede teacher checking.")
        fields(p, "point_verdicts")
        points = {x["point_id"]: x for x in criterion["scoring_points"] if x["problem_id"] in exam["problem_ids"]}
        checks = _list(p["point_verdicts"], "point_verdicts")
        require(len(checks) == len(points) and {x["point_id"] for x in checks} == set(points), "POINT_COVERAGE", "Check exactly the frozen official scoring points.")
        if "point_verdicts" in exam: require(exam["point_verdicts"] == checks, "JUDGMENT_CHANGED", "Resolve the original flags; do not replace a historical point judgment.")
        mapping = {x["point_id"]: x for x in exam["self_assessment"]["mapping"]}
        for check in checks:
            fields(check, "point_id", "judgment", "rationale")
            require(check["judgment"] in {"hit", "miss", "equivalent"}, "POINT_VERDICT", "A point is hit, missed or follows an equivalent path.")
            _text(check["rationale"], "point rationale")
            if (check["judgment"] == "equivalent" or check["judgment"] != mapping[check["point_id"]]["judgment"]) and check["point_id"] not in exam["flags"]:
                exam["flags"][check["point_id"]] = {"status": "pending", "point": deepcopy(points[check["point_id"]]), "teacher_judgment": deepcopy(check), "student_mapping": deepcopy(mapping[check["point_id"]])}
        exam["point_verdicts"] = deepcopy(checks)
        if any(x["status"] == "pending" for x in exam["flags"].values()):
            exam.update(status="flagged", passed=None, waiting_for="student_scoring_countersign")
            return [put("exam", p["exam_id"], exam)]
        scores = {pid: 0 for pid in exam["problem_ids"]}
        for check in checks:
            flag = exam["flags"].get(check["point_id"])
            counts = flag["decision"] == "accept" if flag else check["judgment"] == "hit"
            if counts: scores[points[check["point_id"]]["problem_id"]] += points[check["point_id"]]["max_score"]
        ratings = [{"problem_id": pid, "score": score, "verdict": "correct" if score == criterion["max_scores"][pid] else "partial" if score else "incorrect", "rationale": "Replayed frozen official scoring points, student mapping and resolved flags."} for pid, score in scores.items()]
        ratings = _ratings(attempt, criterion, ratings)
        bank = _read(state, request, "exam_bank", exam["bank_id"])
        if exam["exam_type"] != "quiz":
            for pid in {bank["problems"][qid]["paper_id"] for qid in exam["problem_ids"]}:
                if pid not in bank["used_papers"]: bank["used_papers"].append(pid)
                bank["papers"][pid]["pool"] = "practice"
            effects.append(put("exam_bank", exam["bank_id"], bank))
        maximum = sum(criterion["max_scores"][pid] for pid in exam["problem_ids"])
        pass_score = maximum*exam["parameters"]["pass_percent"][exam["exam_type"]]/100
        exam["paper_percent"] = sum(r["score"] for r in ratings)/maximum*100
    else:
        # A historical imported exam can retain a score, but is never upgraded to a source-qualified exam.
        fields(p, "ratings")
        ratings = _ratings(attempt, criterion, p["ratings"])
        pass_score = criterion["pass_score"]
    total = sum(r["score"] for r in ratings)
    eligible = all(r["evidence_class"] not in {"assisted", "polluted"} for r in ratings)
    eligible = eligible and bool(exam.get("bank_id"))
    exam.update(status="graded", review_id=p["review_id"], score=total, pass_score=pass_score, independently_eligible=eligible, passed=total >= pass_score and not exam.get("timed_out") and eligible, uncertain=any(r["verdict"] == "uncertain" for r in ratings), waiting_for="settlement")
    if exam["uncertain"]: exam["passed"] = None
    review = {"attempt_id": exam["attempt_id"], "criterion_id": exam["criterion_id"], "ratings": ratings, "teacher": teacher, "exam_id": p["exam_id"]}
    if supersedes:
        review.update(supersedes=supersedes, correction_reason=p["correction_reason"])
    if episode_evidence.rules5() and p.get("evidence") is not None:
        claims = p["evidence"]
        require(isinstance(claims, dict) and set(claims) <= set(exam["problem_ids"]),
                "EPISODE_REF_MISMATCH", "Evidence must name a reviewed exam problem.")
        for rating in ratings:
            if rating["problem_id"] in claims:
                rating["evidence"] = claims[rating["problem_id"]]
    _review_vectors(state, p, review, exam=True)
    if exam.get("bank_id"):
        review.update(scoring_points=criterion["scoring_points"], self_assessment=exam["self_assessment"], point_verdicts=exam["point_verdicts"], flags=exam["flags"], optimization_feedback=deepcopy(p.get("optimization_feedback", [])))
    return effects + [put("review", p["review_id"], review), put("exam", p["exam_id"], exam)]


def _course_retake(state, request, p):
    """The learner retakes after a final failure: the same course stays ongoing and keeps its mistakes; the next exam needs
    a newly built assessment pool (user ruling on COV-1 B3-70, DEV13b-1)."""
    fields(p, "id", "exam_id")
    decision = require_student(request)
    course = _read(state, request, "course", p["id"])
    exam = _read(state, request, "exam", p["exam_id"])
    activity = get(state, "activity", exam["activity_id"])
    require(activity.get("course_id") == p["id"] and exam.get("settlement") == "failed_final", "RETAKE_NOT_AVAILABLE",
            "A retake follows this course's failed final retake.")
    require(course.get("status") in ("ongoing", "closed_incomplete"), "COURSE_STATE", "A retake continues an ongoing course or reopens one closed incomplete.")
    cycles = course.setdefault("retake_cycles", [])
    require(not any(c["after_exam_id"] == p["exam_id"] for c in cycles), "RETAKE_EXISTS", "This failure already started a retake.")
    cycles.append({"after_exam_id": p["exam_id"], "decision": decision, "reopened_from": course["status"]})
    course["status"] = "ongoing"
    return [put("course", p["id"], course)]


_HANDLERS = {
    "retest.decide": daily_retest.decide, "retest.problem.prepare": daily_retest.prepare,
    "retest.problem.present": daily_retest.present, "attempt.receive": daily_retest.receive,
    "course.retake.start": _course_retake, "retest.skip": retests._retest_skip, "retest.policy.set": retests._retest_policy,
    "source.register": _source_register, "page.register": _page_register, "scope.create": _scope_create,
    "block.create": _block_create, "lessonmap.create": _map_create, "preparation.create": _prepare,
    "lesson.prepare_next": _lesson_prepare_next,
    "block.supplement.record": _block_supplement, "cloud.anchor.resolve": _cloud_anchor_resolve,
    "session.start": _session_start, "session.class.bind": _session_class_bind,
    "retest.invalidate_duplicate": retests._retest_invalidate_duplicate, "scan.record": _scan_record, "session.opening": _opening,
    "ticket.issue": _ticket_issue, "block.present": _block_present,
    "comprehension.submit": _comprehension_submit, "criterion.create": _criterion_create,
    "comprehension.record": _comprehension_record, "feeling.record": _feeling_record,
    "comprehension.assess": _comprehension_assess, "comprehension.correct": _comprehension_correct,
    "comprehension.recover": _comprehension_recover,
    "coverage.decide": _coverage_decide, "session.close": _session_close,
    "block.defer": _block_defer, "block.confirm": _block_confirm, "exercise.closure.set": _exercise_closure_set, "question.problem.backfill": _question_problem_backfill,
    "exercise.configure": _exercise_configure, "problem.add": _problem_add,
    "exercise.reorder": _exercise_reorder, "exercise.source_order.confirm": _exercise_source_order, "hint.authorize": _hint_authorize,
    "hint.record": _hint_record, "attempt.submit": _attempt_submit, "review.record": _review_record,
    "exam.select": _selection,
    "retest.plan": retests._retest_plan,
}
ACTIONS = frozenset(_HANDLERS) | {"question.open", "question.answer", "question.close", "question.reopen", "mistake.record", "mistake.retest", "exam.create", "exam.submit", "exam.grade", "exam.self_assess", "exam.flag.confirm", "exam.reminder", "exam.settle", "exam.review.complete", "exam_bank.register", "exam_bank.import", "exam_bank.freeze", "exam_bank.expose", "ocr.capture", "ocr.correct", "ocr.verify", "page.from_ocr", "variant.create", "variant.admit", "aged_review.create", "aged_review.authorize"}
ACTIONS = ACTIONS | {"mistake.recur", "exam.process.record", "exam.recover_mistakes", "question.merge", "retest.pause", "retest.resume", "retest.result"}
ACTIONS = ACTIONS | {"learning_structure.configure", "learning_segment.complete", "aged_review.window"}
ACTIONS = ACTIONS | {"exam.reinforcement.configure", "exam.reinforcement.record", "exam.reinforcement.correct"}
_EXECUTION_ACTIONS = {"retest.execution.start", "retest.execution.record", "retest.execution.end", "retest.execution.exception.resolve"}
ACTIONS = ACTIONS | _EXECUTION_ACTIONS | {"attempt.help.declare"}


_RULES5_PAYLOAD_FIELDS = {
    "attempt.submit": {"answer_occurred", "episode_facts", "retest_plan_id"},
    "comprehension.submit": {"answer_occurred", "episode_facts", "relates_to", "variant_id"},
    "comprehension.assess": {"answer_occurred", "episode_facts", "evidence", "judgment_id", "vector", "relates_to", "variant_id"},
    "comprehension.record": {"evidence", "judgment_id", "vector"},
    "comprehension.correct": {"evidence", "judgment_id", "vector"},
    "hint.authorize": {"retest_plan_id"},
    "hint.record": {"help_id", "occurred", "source_ref", "episode", "window_id", "retest_plan_id"},
    "exam.grade": {"evidence", "vector"},
    "mistake.retest": {"source", "episode", "judgment_ref", "time_ref", "attribution_reason"},
    "retest.pause": {"occurred"}, "retest.resume": {"occurred"},
    "learning_structure.configure": {"progress_basis"},
    "variant.create": {"block_id"},
}


def plan(state: dict, request: dict) -> list[dict]:
    """Validate one named learning action and return complete atomic effects."""
    fields(request, "action", "payload")
    action = request["action"]; p = request["payload"]
    require(isinstance(p, dict), "INVALID_PAYLOAD", "Payload must be an object.")
    if "problem_id" in p:
        _problem_id(p["problem_id"], "problem_id")
    try:
        episode_evidence.guard_fields(p, _RULES5_PAYLOAD_FIELDS.get(action, ()))
        if action in {"attempt.submit", "exam.submit"} and isinstance(p.get("answers"), list):
            for answer in p["answers"]:
                if isinstance(answer, dict):
                    derived = {"episode_evidence", "observed_exposure", "criterion_frozen_before_answer", "episode_declarations", "variant_id"}
                    if action == 'attempt.submit' and episode_evidence.rules11():
                        derived |= {'criterion_id', 'session_id', 'student', 'original_text', 'retest_rule', 'retest_target'}
                    episode_evidence.guard_fields(answer, derived | {"occurred", "help_window_id", "relates_to"})
                    require(not derived & answer.keys(), "EPISODE_REF_INVALID", "Use validated episode_facts for answer evidence.")
                    require(action != "exam.submit" or not {"help_window_id", "relates_to"} & answer.keys(),
                            "EXAM_ISOLATION", "Examination submissions retain their isolated answer evidence.")
        if action in {"review.record", "exam.grade"} and isinstance(p.get("ratings"), list):
            for rating in p["ratings"]:
                if isinstance(rating, dict):
                    require("retest_target" not in rating and ("retest_result" not in rating or
                            (action == "review.record" and episode_evidence.rules11())),
                            "OBJECTIVE_RESULTS", "Assess a frozen retest target through review.record.")
                    episode_evidence.guard_fields(rating, {"evidence", "episode_evidence", "vector", "parts"})
                    require(not {"episode_evidence", "vector"} & rating.keys(), "EPISODE_REF_INVALID", "Use validated rating evidence fields.")
        if action == "attempt.help.declare":
            return episode_evidence.declare(state, request, p)
        if action in _EXECUTION_ACTIONS:
            episode_evidence.require_rules5()
            return retests.plan_execution(state, request, p)
        if action in _HANDLERS:
            return _HANDLERS[action](state, request, p)
        if action.startswith("ocr.") or action == "page.from_ocr": return _ocr(state, request, p, action)
        if action.startswith("variant.") and action in ACTIONS: return retests._variant(state, request, p, action)
        if action.startswith("aged_review.") and action in ACTIONS: return retests._aged_review(state, request, p, action)
        if action in {"learning_structure.configure", "learning_segment.complete"}: return _learning_structure(state, request, p, action)
        if action.startswith("retest.") and action in ACTIONS: return retests._retest_progress(state, request, p, action)
        if action.startswith("question.") and action in ACTIONS: return _question(state, request, p, action)
        if action.startswith("mistake.") and action in ACTIONS: return retests._mistake(state, request, p, action)
        if action.startswith("exam_bank.") and action in ACTIONS: return _exam_bank(state, request, p, action)
        if action.startswith("exam.") and action in ACTIONS: return _exam(state, request, p, action)
        raise DomainError("UNKNOWN_ACTION", f"Unknown learning action: {action}")
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise DomainError("LEARNING_VALIDATION_UNRESOLVED", "Learning validation could not resolve the request and stored object shape.",
                          {"reason": str(exc)}) from exc
