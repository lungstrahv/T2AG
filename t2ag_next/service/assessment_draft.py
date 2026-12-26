"""Bind only mechanical coordinates. Judgments, wording and decisions stay with the teacher."""
from copy import deepcopy

from t2ag_next.core.model import DomainError, fields, require
from t2ag_next.domains.course import episode_evidence as evidence
from .submission_preflight import preflight_submission


def _bind(payload, **values):
    for field, value in values.items():
        if value is None:
            continue
        require(payload.get(field, value) == value, "EPISODE_REF_MISMATCH",
                f"Use the retained {field} of this question and answer.")
        payload[field] = deepcopy(value)


def _bind_members(payload, field, pid):
    members = payload.get(field)
    if members is None:
        return
    require(isinstance(members, list) and len(members) == 1 and isinstance(members[0], dict),
            "INVALID_PAYLOAD", "Draft one question at a time. Use submission-preflight for multi-problem work.")
    _bind(members[0], problem_id=pid)


def _steps(state, steps, ctx):
    aid, sid = ctx["activity_id"], ctx["session_id"]
    episode = ctx["episode"]
    ordinary = ctx["intent"] == "comprehension"
    pid, plan_id = ctx.get("problem_id"), ctx.get("plan_id")
    opened = [row["id"] for row in ctx.get("exceptions", []) if row["status"] == "open"]
    for step in steps:
        require(isinstance(step, dict) and isinstance(step.get("payload"), dict),
                "INVALID_PAYLOAD", "Supply one action, actor and object payload per step.")
        action, p = step.get("action"), step["payload"]
        if action == "attempt.help.declare":
            require(episode, "SUBMISSION_MISSING", "Identify the actual answer receiving the declaration.")
            _bind(p, target=episode)
        elif ordinary and action == "comprehension.assess":
            _bind(p, session_id=sid, block_id=ctx["block_id"], criterion_id=ctx["criterion_id"])
            if isinstance(p.get("student"), dict) and "answer" not in p:
                _bind(p, answer=p["student"].get("text"))
            if p.get("response_id"):
                episode = {"kind": "block", "id": ctx["block_id"], "response_id": p["response_id"]}
        elif ordinary and action in ("comprehension.record", "comprehension.correct"):
            saved = ctx["episode"]
            require(saved and saved["response_id"], "RESPONSE_MISSING", "Recover the actual saved response first.")
            require("answer" not in p and (action == "comprehension.correct" or "student" not in p),
                    "INVALID_PAYLOAD", "Judge the retained answer. Use comprehension.assess for a new answer.")
            _bind(p, session_id=sid, block_id=ctx["block_id"], response_id=saved["response_id"])
            if action == "comprehension.record" or "criterion_id" in p:
                _bind(p, criterion_id=ctx["criterion_id"])
        elif ordinary and action == "question.close":
            require(p.get("question_id") in ctx["open_question_ids"], "QUESTION_NOT_ANSWERED",
                    "Name a still-open question of this gate with an actual resolution.")
        elif ordinary and action == "ticket.issue":
            _bind(p, session_id=sid)
        elif ordinary:
            raise DomainError("PREFLIGHT_ACTION", "Use a comprehension action or the general submission preflight.")
        elif action == "retest.problem.prepare":
            _bind(p, plan_id=plan_id, slot_index=ctx["slot_index"], session_id=sid)
        elif action == "retest.problem.present":
            _bind(p, plan_id=plan_id, slot_index=ctx["slot_index"], session_id=sid, problem_id=pid,
                  criterion_id=ctx["criterion_id"], body_sha256=ctx["preparation"].get("binding", {}).get("body_sha256"))
        elif action == "attempt.submit":
            require(pid and ctx.get("criterion"), "RETEST_NOT_PRESENTED", "Recover the actual question and criterion.")
            _bind(p, activity_id=aid, session_id=sid, retest_plan_id=plan_id)
            if p.get("message_id"):
                _bind(p, problem_id=pid)
            else:
                _bind_members(p, "answers", pid)
            if episode:
                fields(p, "relation")
                require(p["relation"] != "first", "SUBMISSION_RELATION", "Relate the new answer to this draft.")
                _bind(p, prior_episode=episode)
            if p.get("attempt_id"):
                episode = {"kind": "attempt", "id": p["attempt_id"], "problem_id": pid}
        elif action == "hint.record":
            require(pid, "PROBLEM_MISSING", "Choose the actual displayed question.")
            _bind(p, session_id=sid, problem_id=pid)
            if ctx["preparation"]["route"] == "opening":
                _bind(p, retest_plan_id=plan_id)
            if "episode" in p:
                require(episode and p["episode"] == episode, "EPISODE_REF_MISMATCH", "Use this actual answer.")
        elif action == "review.record":
            require(episode, "SUBMISSION_MISSING", "Review an identified submission.")
            _bind(p, attempt_id=episode["id"], criterion_id=ctx["criterion_id"])
            _bind_members(p, "ratings", pid)
        elif action in ("mistake.retest", "retest.result", "retest.execution.record",
                        "retest.execution.exception.resolve", "mistake.record", "mistake.recur"):
            _result_step(state, ctx, action, p, opened)
        else:
            raise DomainError("PREFLIGHT_ACTION", "Use a scoped assessment action or general submission-preflight.")


def _result_step(state, ctx, action, p, opened):
    plan_id, index = ctx["plan_id"], ctx["slot_index"]
    if action == "retest.execution.exception.resolve":
        _bind(p, plan_id=plan_id)
        if len(opened) == 1:
            _bind(p, exception_id=opened[0])
        require(p.get("exception_id") in opened,
                "RETEST_EXECUTION_SLOT", "Identify the actual open exception for this slot.")
        opened.remove(p["exception_id"])
        return
    score, ref = ctx["score_episode"], ctx["judgment_ref"]
    require(score and ref, "RETEST_EVIDENCE", "Recover a committed effective review before drafting results.")
    require(not ctx["plan_result"], "RETEST_SLOT_OCCUPIED", "The slot already has its result.")
    pid = ctx["problem_id"]
    if action == "retest.execution.record":
        require(not ctx["recorded"] or p.get("exception"), "RETEST_SLOT_OCCUPIED", "This answer is already bound.")
        daily = ctx["preparation"]["route"] == "daily"
        bound = ctx["first_episode"] if daily else score
        _bind(p, plan_id=plan_id, slot_index=index, session_id=ctx["session_id"],
              episode=bound, source_refs=ctx["source_refs"])
        if bound == score:
            _bind(p, judgment_ref=ref)
        if isinstance(p.get("exception"), dict) and p["exception"].get("id"):
            opened.append(p["exception"]["id"])
    elif action == "retest.result":
        _bind(p, plan_id=plan_id, slot_index=index, review_id=ref["id"], problem_id=pid)
        if ctx.get("coverage_mistake_id"):
            _bind(p, mistake_id=ctx["coverage_mistake_id"])
        elif ctx.get("coverage_mistake_ids"):
            fields(p, "mistake_id")
            require(p["mistake_id"] in ctx["coverage_mistake_ids"], "RETEST_ERROR_NOT_RECOVERED",
                    "Choose one matching coverage mistake for this problem and effective review.")
    elif action == "mistake.retest":
        require(ctx["mistake_id"] and not ctx["credit"], "RETEST_DUPLICATE",
                "Only an unregistered mistake slot needs a new formal result.")
        basis = evidence.answer_basis(state, score)
        _bind(p, mistake_id=ctx["mistake_id"], variant_id=ctx["variant_id"],
              session_id=basis["session_id"], happened_at=basis["occurred"].get("at"))
        if p.get("source") == "in_class":
            _bind(p, episode=score, judgment_ref=ref)
        else:
            _bind(p, review_id=ref["id"], problem_id=pid)
        if "review_sheet_ids" in ctx:
            require(p.get("review_sheet_id") in ctx["review_sheet_ids"], "AGED_REVIEW_SOURCE",
                    "Supply the authorized review_sheet_id covering this actual mistake.")
    else:
        _bind(p, review_id=ref["id"], problem_id=pid)


def draft_assessment(state, spec, context):
    ref = spec["basis_ref"]
    steps = deepcopy(spec["steps"])
    require(isinstance(steps, list) and steps, "BATCH_INVALID", "Supply ordered teacher-selected steps.")
    try:
        _steps(state, steps, context)
    except DomainError as error:
        return {"ok": False, "candidate_batch": None, "gaps": [error.as_dict()], "changed": [],
                "blocked": list(range(len(steps))), "unchecked": ["ordered domain simulation"],
                "next_action": "Keep the original draft. Verify the indicated question or receipt."}
    return preflight_submission(state, {"request_id": spec["request_id"], "steps": steps,
                                        "basis_expected": ref["basis_expected"],
                                        "source_revision": ref["source_revision"]}, _teacher_preview=True)
