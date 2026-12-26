"""Compact teacher receipts derived from the exact committed snapshot only."""

from t2ag_next.core.model import get
from t2ag_next.domains.course import episode_evidence as evidence, retests
from .assessment_context import _assessment, _chain, _stop, plan_preparation


def _opening_hint_slot(state, plan, details, aid, pid):
    """Opening hints have no daily presentation. Never borrow another problem's draft."""
    matches = []
    for item in details:
        first = item.get("first_episode")
        index = item["slot_index"]
        if first:
            if first.get("kind") == "attempt" and first.get("problem_id") == pid:
                basis = evidence.answer_basis(state, first)
                if basis and basis["activity_id"] == aid:
                    matches.append(index)
        elif retests._matches_slot(state, plan, plan["slots"][index], {"kind": "attempt", "problem_id": pid},
                                   {"activity_id": aid}):
            matches.append(index)
    return matches[0] if len(matches) == 1 else None


def add_assessments(state, steps, result):
    """Coalesce ordered actions by assessed block or by plan slot after all effects."""
    plans, blocks, opening_hints = {}, {}, {}
    head = {"request_id": result["request_id"], "revision": result["revision"]}

    def include(plan_id, index=None):
        if plan_id:
            slots = plans.setdefault(plan_id, set())
            if index is not None:
                slots.add(index)

    def attempt(identity, pid=None):
        saved = get(state, "attempt", identity, False) or {}
        link = saved.get("submission") or {}
        if link.get("plan_id"):
            include(link["plan_id"], link.get("slot_index"))
            return
        aid = saved.get("activity_id")
        if not aid:
            return
        exercise = get(state, "exercise", aid, False) or {}
        for row in saved.get("answers", []):
            if pid is None or pid == row["problem_id"]:
                binding = exercise.get("presentations", {}).get(row["problem_id"], {})
                include(binding.get("plan_id"), binding.get("slot_index"))

    for step in steps:
        action, payload = step["action"], step["payload"]
        if action in ("comprehension.assess", "comprehension.record", "comprehension.correct"):
            blocks[payload["block_id"], payload["response_id"]] = True
        elif action == "retest.plan":
            result["preparation"] = plan_preparation(state, payload["plan_id"])
            include(payload["plan_id"])
        elif action.startswith("retest."):
            include(payload.get("plan_id"), payload.get("slot_index"))
            if action == "retest.execution.exception.resolve":
                plan = get(state, "retest_plan", payload["plan_id"])
                for row in plan["execution"]["exceptions"]:
                    if row["id"] == payload["exception_id"]:
                        include(payload["plan_id"], row["slot_index"])
        elif action in ("attempt.submit", "review.record"):
            attempt(payload["attempt_id"])
        elif action == "attempt.help.declare":
            episode = evidence.canonical_episode(payload.get("target") or {})
            if episode.get("kind") == "attempt":
                attempt(episode["id"], episode["problem_id"])
            elif episode.get("kind") == "block":
                blocks[episode["id"], episode["response_id"]] = True
        elif action == "hint.record":
            session = get(state, "session", payload["session_id"])
            exercise = get(state, "exercise", session["activity_id"])
            binding = exercise.get("presentations", {}).get(payload["problem_id"], {})
            plan_id = payload.get("retest_plan_id") or binding.get("plan_id")
            include(plan_id, binding.get("slot_index"))
            if plan_id and not binding:
                opening_hints.setdefault(plan_id, set()).add((session["activity_id"], payload["problem_id"]))
        elif action in ("mistake.retest", "session.close"):
            for effect in result["effects"]:
                if effect["kind"] != "mistake":
                    continue
                for row in effect["data"].get("retests", []):
                    if (action == "mistake.retest" and row.get("credit_id") != step["request_id"]
                            or action == "session.close" and row.get("session_id") != payload["session_id"]):
                        continue
                    if row.get("attempt_id"):
                        attempt(row["attempt_id"], row.get("problem_id"))

    receipts = []
    for bid, rid in blocks:
        block = get(state, "block", bid)
        episode = {"kind": "block", "id": bid, "response_id": rid}
        aid = block["activity_id"]
        receipts.append({**head, "intent": "comprehension", "activity_id": aid,
                         "block_id": bid, "criterion_id": block.get("criterion_id"),
                         "episode": episode, "assessment": _assessment(state, episode),
                         "block_status": block["status"], "stop": _stop(state, aid)})
    for identity, slots in plans.items():
        view = retests.execution_view(state, identity)
        if not view:
            continue
        plan = get(state, "retest_plan", identity)
        for aid, pid in opening_hints.get(identity, ()):
            include(identity, _opening_hint_slot(state, plan, view["slot_details"], aid, pid))
        sid = (plan.get("execution") or {}).get("current_session_id") or plan.get("session_id")
        session = get(state, "session", sid, False) if sid else None
        common = {**head, "intent": "retest", "plan_id": identity, "session_id": sid,
                  "formal_plan_status": plan["status"], "execution_status": view["status"],
                  "remaining_assessment_slots": view["remaining_assessment_slots"],
                  "slots_without_result": view["slots_without_result"], "credit_counts": view["credit_counts"]}
        if session:
            common.update(activity_id=session["activity_id"], stop=_stop(state, session["activity_id"]))
        selected = [item for item in view["slot_details"] if item["slot_index"] in slots]
        if not selected:
            receipts.append(common)
        for item in selected:
            current = item.get("current_episode")
            rows = _chain(state, current) if current and current["kind"] == "attempt" else []
            relations = [{k: row[k] for k in ("episode", "relation", "prior_episode", "continues_first_attempt")}
                         for row in rows]
            receipts.append({**common, **item, "submissions": relations})
    if receipts:
        result["assessment_receipts"] = receipts
