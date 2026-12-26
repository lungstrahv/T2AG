"""Course retest selection, execution evidence and formal mistake-cycle rules."""
from copy import deepcopy
import math
import random

from t2ag_next.core.model import DomainError, fields, get, put, require, require_student, version
from t2ag_next.domains.common import student_learning_day

from . import episode_evidence as evidence
from .knowledge_verification import knowledge_verification
from .shared import (
    _class_anchor, _context, _course_activity, _list, _new, _number, _objects,
    _read, _standing_judgment, _student_choice, _teacher, _text, _timestamp,
    _unclosed_questions, digest,
)


RETEST_POLICIES = ("every_class", "when_due")
LEGACY_CYCLE_BASELINE_VERSION = 1


def mistake_basis(state, mistake):
    """A superseded cause cannot schedule practice. Independent recurrences can."""
    valid, invalid = [], []
    for row in [mistake, *mistake.get('recurrences', [])]:
        rid, pid = row.get('review_id'), row.get('problem_id')
        if not rid:
            # Old imports and lesson mistakes have no review identity. The
            # separate lesson correction rule already protects cited answers.
            continue
        review = get(state, 'review', rid, False) or {}
        episode = {'kind': 'attempt', 'id': review.get('attempt_id'), 'problem_id': pid}
        ref = {'kind': 'review', 'id': rid, 'member': {'problem_id': pid}}
        current = evidence.effective_judgment(state, episode)
        source = {'episode': episode, 'judgment_ref': ref,
                  'current_ref': current['judgment_ref'], 'root_cause': row.get('root_cause')}
        if (current['effective'] and current['verdict'] in ('incorrect', 'partial')
                and ref in [current['judgment_ref'], *current['equivalent_refs']]):
            valid.append(source)
        else:
            invalid.append(source)
    return {'active': bool(valid) or not mistake.get('review_id'), 'valid': valid, 'invalid': invalid}


def _active_cause(state, mistake):
    return not evidence.rules10() or mistake_basis(state, mistake)['active']


def _require_cause(state, mistake):
    require(_active_cause(state, mistake), 'RETEST_CAUSE_CHANGED',
            'The original judgment no longer supports this target. Recheck the affected slot.')


def targeted(state, mistake, *, opening=False, explicit=False):
    """Only an unchanged, supported teacher decision affects future practice."""
    if not _active_cause(state, mistake):
        return False
    decisions = mistake.get('teaching_decisions', [])
    if not evidence.rules10() or not decisions:
        return True
    last = decisions[-1]
    current = evidence.effective_judgment(state, last['episode'])
    still_current = (last['recurrences'] == len(mistake.get('recurrences', []))
                     and last['credits'] == len(mistake.get('retests', []))
                     and current['effective'] and last['judgment_ref'] in
                     [current['judgment_ref'], *current['equivalent_refs']]
                     and (last['disposition'] != 'sufficient' or current['independent'] == 'verified'))
    if not still_current:
        return True
    if opening and explicit and last['disposition'] != 'sufficient':
        return True
    return last['disposition'] == 'special' and (not opening or last.get('timing') == 'opening')


def settle_session(state, request, session_id):
    """Plan the formal mistake-cycle effects of closing this actual session."""
    effects = []
    for mid, mistake in _objects(state, "mistake"):
        if mistake.get("pending_settlement", {}).get("session_id") == session_id:
            mistake = _read(state, request, "mistake", mid)
            pending = mistake.pop("pending_settlement")
            if pending.get('credit_id'):
                result = next(row for row in mistake['retests'] if row.get('credit_id') == pending['credit_id'])
                current = credit_status(state, result)
                if not _active_cause(state, mistake):
                    current.update(current_eligibility='ineligible', current_result=None,
                                   reasons=[*current['reasons'], 'cause_changed'])
                result['final_basis'] = deepcopy(current)
                if current['current_eligibility'] == 'eligible':
                    result['result'] = current['current_result']
                    result['independent'] = current['independent'] == 'verified'
                    result['settled'] = True
                    _update_cycle(mistake, result['result'])
                else:
                    result.update(settlement_status='voided_before_settlement', settled=False)
                effects.append(put('mistake', mid, mistake))
                continue
            mistake.update(pending["changes"])
            for result in mistake["retests"]:
                if result["session_id"] == session_id:
                    result["settled"] = True
            effects.append(put("mistake", mid, mistake))
    return effects

def class_start_retest(state, course):
    """The class-start check that applies to a course (DEV13b-2, user rulings).

    A course setting wins; otherwise Mastery (any learning mode) follows the learner's setting, unset meaning every
    class; Project and Praxis default to reminders when something is due, without a gate.
    """
    if course.get("class_start_retest") in RETEST_POLICIES:
        return course["class_start_retest"]
    if course.get("course_type", "mastery") != "mastery":
        return "when_due"
    student = get(state, "student", "current", False) or {}
    return student.get("class_start_retest") if student.get("class_start_retest") in RETEST_POLICIES else "every_class"

def _class_check_handled(state, request, session_id, session):
    read = (lambda kind, ident: get(state, kind, ident)) if request is None else (lambda kind, ident: _read(state, request, kind, ident))
    anchor = _class_anchor(session_id, session)
    if session.get('same_class_as'):
        for identity, plan in _objects(state, 'retest_plan'):
            if (plan.get('course_id') == session['course_id'] and plan.get('group_id')
                    and plan.get('class_session_id') == session['same_class_as']
                    and (plan.get('execution') or {}).get('status') in ('paused', 'ended')):
                read('retest_plan', identity)
                return True
    root = session if anchor == session_id else read("session", anchor)
    candidates = [session, root]
    previous_id = session.get("class_continuation", {}).get("previous_session_id")
    visited = {session_id, anchor}
    while previous_id and previous_id not in visited:
        visited.add(previous_id)
        previous = read("session", previous_id)
        candidates.append(previous)
        previous_id = previous.get("class_continuation", {}).get("previous_session_id")
    for candidate in candidates:
        if candidate.get("retest_decision", {}).get("choice") == "skip":
            return True
        historical = candidate.get("prior_check_handled")
        if historical and historical.get("class_session_id") == anchor:
            return True
    session_metadata = dict(_objects(state, "session"))
    for ident, plan in _objects(state, "retest_plan"):
        if plan.get("course_id") != session["course_id"] or plan.get("status") == "invalidated":
            continue
        plan_session_id = plan.get("claimed_session_id", plan.get("session_id"))
        execution = plan.get("execution")
        if execution is not None:
            if execution.get("class_session_id") == anchor and execution.get("status") in {"paused", "ended"}:
                read("retest_plan", ident)
                return True
            continue
        if plan.get("status") not in {"complete", "paused"}:
            continue
        plan_session = session_metadata.get(plan_session_id)
        if not plan_session or (session_id not in plan.get("session_ids", [plan_session_id]) and _class_anchor(plan_session_id, plan_session) != anchor):
            continue
        read("session", plan_session_id)
        read("retest_plan", ident)
        return True
    return False

def _legacy_retest_due(state, mistake, learning_date):
    """The first new result consumes the preserved historical due condition."""
    if not mistake.get("legacy_cycle_baseline") or mistake.get("retests"):
        return True
    if mistake.get("recovery_not_before"):
        return learning_date >= mistake["recovery_not_before"]
    anchor, minimum = mistake.get("recovery_learning_date_anchor"), mistake.get("recovery_min_subsequent_learning_dates")
    if not anchor or type(minimum) is not int or minimum <= 0:
        return False
    return len(_learning_dates(state, mistake["course_id"], anchor, learning_date)) >= minimum


def _learning_dates(state, course_id, after, through):
    spans = _objects(state, "timespan")
    replaced = {span["corrects"] for _, span in spans if span.get("corrects")}
    activities = dict(_objects(state, "activity"))
    dates = {
        span["learning_day"] for identity, span in spans
        if identity not in replaced and span.get("quality") in {"exact", "estimated"}
        and span.get("learning_day") and (
            span.get("course_id") or activities.get(span.get("activity_id"), {}).get("course_id")
        ) == course_id
    }
    dates.update(
        day["learning_day"] for _, session in _objects(state, "session") if session.get("course_id") == course_id
        for day in session.get("learning_days", [])
    )
    return sorted(day for day in dates if after < day <= through)

def _lesson_mistake(state, request, p):
    """A formal mistake from a lesson answer judged incorrect under its frozen criterion (COV-1 B3-38, DEV13b-1)."""
    fields(p, "mistake_id", "block_id", "response_id", "session_id", "root_cause")
    _teacher(request); _new(state, "mistake", p["mistake_id"])
    block = _read(state, request, "block", p["block_id"])
    judgment = _standing_judgment(block.get("judgments", []), p["response_id"])
    require(judgment is not None and judgment["verdict"] == "incorrect", "MISTAKE_EVIDENCE",
            "A lesson mistake needs an actual answer judged incorrect under its frozen criterion.")
    require(not any(m.get("block_id") == p["block_id"] and m.get("response_id") == p["response_id"] for _, m in _objects(state, "mistake")),
            "MISTAKE_DUPLICATE", "Do not count one lesson answer twice.")
    session = _read(state, request, "session", p["session_id"])
    require(session["activity_id"] == block["activity_id"], "MISTAKE_SESSION", "Name the session in which this lesson answer was given.")
    activity, _ = _course_activity(state, request, block["activity_id"])
    _text(p["root_cause"], "root_cause")
    knowledge = p.get("knowledge_key", p["root_cause"])
    require(not any(m.get("course_id") == activity["course_id"] and m.get("knowledge_key") == knowledge for _, m in _objects(state, "mistake")),
            "MISTAKE_KEY_EXISTS", "Merge recurrence into the existing knowledge point.")
    require(p.get("knowledge_type", "technical") in {"technical", "factual", "conceptual"}, "PRAXIS_KNOWLEDGE_BOUNDARY",
            "Knowledge probes cannot certify discipline or practical judgment.")
    return [put("mistake", p["mistake_id"], {"course_id": activity["course_id"], "activity_id": block["activity_id"], "origin": "lesson_block",
            "block_id": p["block_id"], "response_id": p["response_id"], "problem_id": None, "review_id": None, "original_attempt_id": None,
            "origin_session_id": p["session_id"], "knowledge_key": knowledge, "root_cause": p["root_cause"], "status": "active", "retests": [],
            "independent_streak": 0, "failed_retests": 0, "cycle_start": 0, "recurrences": []})]

def _require_fresh_retest(retests, probe, surface_sha256):
    require(not retests or retests[-1]["probe"] != probe, "RETEST_REPETITION", "Consecutive retests require a different probe.")
    require(not any(result["surface_sha256"] == surface_sha256 for result in retests), "RETEST_REPETITION", "Repeating the same surface question is not new retrieval.")


def _plan_pending_slot_indices(plan):
    """Return unsettled slot indices for a retest_plan, honoring claimed slices."""
    slots = plan.get("slots", [])
    consumed = {row.get("slot_index") for row in plan.get("results", []) if isinstance(row, dict)}
    indices = plan.get("claimed_slot_indices", range(len(slots)))
    return [index for index in indices if isinstance(index, int) and 0 <= index < len(slots) and index not in consumed]


def _plan_unresolved_mistake_ids(plan):
    """Return ordered mistake IDs from non-skipped, unfinished retest_plan slots."""
    slots = plan.get("slots", [])
    unresolved = []
    for index in _plan_pending_slot_indices(plan):
        slot = slots[index]
        if not isinstance(slot, dict):
            continue
        if slot.get("skipped") is True or slot.get("status") in {"skipped", "done", "complete", "completed", "resolved"}:
            continue
        mistake_id = slot.get("mistake_id")
        if mistake_id and mistake_id not in unresolved:
            unresolved.append(mistake_id)
    return unresolved


def _has_pending_retest_slot(state, course_id, mistake_id):
    """Return True when an active pending retest_plan still owes a result for mistake_id."""
    for _, plan in _objects(state, "retest_plan"):
        if plan.get("course_id") != course_id or plan.get("status") != "pending":
            continue
        execution = plan.get("execution") or {}
        if execution.get("status") not in {None, "running"}:
            continue
        if mistake_id in _plan_unresolved_mistake_ids(plan):
            return True
    return False

def _mistake(state, request, p, action):
    fields(p, "mistake_id")
    if action == 'mistake.retest' and evidence.rules5():
        return _formal_credit(state, request, p)
    if action == "mistake.record" and "block_id" in p:
        return _lesson_mistake(state, request, p)
    fields(p, "review_id", "problem_id")
    review = get(state, "review", p["review_id"])
    require(not review.get("history_only") and not review.get("migration_requires_reconciliation"), "MIGRATION_RECONCILIATION_REQUIRED", "Reconcile uncertain legacy grading before using it as a new retest.")
    require(not any(r.get("supersedes") == p["review_id"] for _, r in _objects(state, "review")), "REVIEW_SUPERSEDED", "A corrected historical judgment cannot be consumed as current retest evidence.")
    attempt = get(state, "attempt", review["attempt_id"])
    if action in {"mistake.record", "mistake.recur"}:
        fields(p, "review_id", "problem_id", "root_cause")
        _teacher(request)
        if action == "mistake.record": _new(state, "mistake", p["mistake_id"])
        activity, _ = _course_activity(state, request, attempt["activity_id"])
        ratings = [r for r in review["ratings"] if r["problem_id"] == p["problem_id"]]
        require(ratings and ratings[0]["verdict"] in {"incorrect", "partial"} and ratings[0]["evidence_class"] not in {"polluted", "legacy_uncertain"}, "MISTAKE_EVIDENCE", "A formal mistake needs known unpolluted answer evidence; unknown historical assistance cannot be assumed clean.")
        if evidence.rules5() and not review.get('exam_id'):
            observed = evidence.read_episode(state, {'kind': 'attempt', 'id': review['attempt_id'], 'problem_id': p['problem_id']})
            require((observed['assessment'] or {}).get('effective') and
                    observed['effective_vector']['reliability']['interference'] == 'clean',
                    'MISTAKE_EVIDENCE', 'A formal mistake needs an effective, verified unpolluted judgment.')
        _text(p["root_cause"], "root_cause")
        knowledge = p.get("knowledge_key", p["root_cause"])
        if action == "mistake.recur":
            mistake = _read(state, request, "mistake", p["mistake_id"])
            require(mistake["course_id"] == activity["course_id"] and mistake["knowledge_key"] == knowledge, "MISTAKE_KEY_MISMATCH", "Recurrence retains the same course and knowledge point.")
            require(not mistake.get("pending_settlement"), "RETEST_PENDING_SETTLEMENT", "Settle pending formal results before merging recurrence.")
            require(not any(x["review_id"] == p["review_id"] and x["problem_id"] == p["problem_id"] for x in mistake.setdefault("recurrences", [])), "MISTAKE_DUPLICATE", "Do not count one source error twice.")
            mistake["recurrences"].append({"review_id": p["review_id"], "problem_id": p["problem_id"], "root_cause": p["root_cause"], "actor": deepcopy(request["actor"])})
            if mistake["status"] == "maintenance":
                mistake.update(status="active", cycle_start=len(mistake["retests"]), independent_streak=0, failed_retests=0, cycle_attempts=0, cycle_successes=0, legacy_cycle_baseline_active=False)
                if mistake.get("cycle") is not None: mistake["cycle"] += 1
            return [put("mistake", p["mistake_id"], mistake)]
        require(not any(m.get("course_id") == activity["course_id"] and m.get("knowledge_key") == knowledge for _, m in _objects(state, "mistake")), "MISTAKE_KEY_EXISTS", "Merge recurrence into the existing knowledge point.")
        require(p.get("knowledge_type", "technical") in {"technical", "factual", "conceptual"}, "PRAXIS_KNOWLEDGE_BOUNDARY", "Knowledge probes cannot certify discipline or practical judgment.")
        return [put("mistake", p["mistake_id"], {"course_id": activity["course_id"], "activity_id": attempt["activity_id"], "problem_id": p["problem_id"], "review_id": p["review_id"], "original_attempt_id": review["attempt_id"], "origin_session_id": attempt.get("session_id"), "knowledge_key": knowledge, "root_cause": p["root_cause"], "status": "active", "retests": [], "independent_streak": 0, "failed_retests": 0, "cycle_start": 0, "recurrences": []})]
    fields(p, "review_id", "problem_id")
    _teacher(request); mistake = _read(state, request, "mistake", p["mistake_id"])
    original_summary = deepcopy(mistake)
    require(not any(r["review_id"] == p["review_id"] and r["problem_id"] == p["problem_id"] for r in mistake["retests"]), "RETEST_DUPLICATE", "One review cannot be counted twice as a retest.")
    require(review["attempt_id"] != mistake.get("original_attempt_id") or p["problem_id"] != mistake.get("problem_id"),
            "RETEST_ORIGINAL_ANSWER", "The original error is not its own retest.")
    require(not any((r.get("attempt_id"), r.get("problem_id")) == (review["attempt_id"], p["problem_id"]) for r in mistake["retests"]),
            "RETEST_DUPLICATE", "A corrected grade of the same answer is not a new independent retest.")
    require(not mistake.get("pending_settlement"), "RETEST_PENDING_SETTLEMENT", "Close the preceding session to settle its provisional result.")
    activity, _ = _course_activity(state, request, attempt["activity_id"])
    original, _ = _course_activity(state, request, mistake["activity_id"])
    require(activity["course_id"] == original["course_id"], "RETEST_COURSE", "A knowledge-point retest may cross activities within its original course.")
    rating = next((r for r in review["ratings"] if r["problem_id"] == p["problem_id"]), None)
    require(rating is not None, "RETEST_EVIDENCE", "Review does not judge the proposed retest problem.")
    require(rating.get("evidence_class") != "legacy_uncertain", "RETEST_ASSISTANCE_UNVERIFIED", "Unknown historical assistance cannot establish a formal cycle result; use a fresh safety-checked variant.")
    fields(p, "variant_id", "session_id", "happened_at")
    variant = _read(state, request, "variant", p["variant_id"])
    require(variant["mistake_id"] == p["mistake_id"] and variant["activity_id"] == attempt["activity_id"] and variant["problem_id"] == p["problem_id"], "RETEST_VARIANT", "The actual answer must judge this knowledge point's safety-checked variant.")
    require(attempt.get("session_id") == p["session_id"] and attempt.get("submitted_at") == p["happened_at"], "RETEST_ATTRIBUTION", "Retain the original answer's session and timestamp.")
    _context(state, request, p["session_id"])
    when = _timestamp(p["happened_at"]); learning_date = student_learning_day(state, when)
    require(_legacy_retest_due(state, mistake, learning_date), "RETEST_RECOVERY_DUE", "Respect the preserved absolute date or count of actual subsequent learning dates.")
    previous = mistake["retests"][-1] if mistake["retests"] else None
    require((previous["session_id"] if previous else mistake.get("origin_session_id")) != p["session_id"], "RETEST_SPACING", "Same-session repetition is current understanding, not delayed retrieval.")
    if previous:
        require((when-_timestamp(previous["happened_at"])).total_seconds() >= 3*86400, "RETEST_SPACING", "Formal retests are at least three days apart.")
    _require_fresh_retest(mistake["retests"], variant["probe"], variant["surface_sha256"])
    if mistake["status"] == "aged":
        fields(p, "review_sheet_id")
        sheet = _read(state, request, "aged_review", p["review_sheet_id"])
        require(sheet["status"] == "authorized" and sheet["activity_id"] == attempt["activity_id"] and p["mistake_id"] in sheet["mistake_ids"], "AGED_REVIEW_SOURCE", "Aged results belong to an authorized review sheet.")
        require(not any(x.get("review_sheet_id") == p["review_sheet_id"] for x in mistake["retests"]), "AGED_REVIEW_DUPLICATE", "One review sheet supplies at most one result per knowledge point.")
    result = "correct" if rating["independent"] else "wrong" if rating["verdict"] == "incorrect" and rating["evidence_class"] != "polluted" else "partial"
    mistake["retests"].append({"review_id": p["review_id"], "attempt_id": review["attempt_id"], "activity_id": attempt["activity_id"], "problem_id": p["problem_id"], "variant_id": p["variant_id"], "session_id": p["session_id"], "probe": variant["probe"], "surface_sha256": variant["surface_sha256"], "independent": rating["independent"], "verdict": rating["verdict"], "result": result, "cycle": p.get("cycle"), "happened_at": p["happened_at"], "learning_date": learning_date, "review_sheet_id": p.get("review_sheet_id")})
    _update_cycle(mistake, result)
    summaries = {"status", "independent_streak", "failed_retests", "cycle_start", "reopen_count", "cycle_attempts", "cycle_successes", "aged_success_streak", "legacy_cycle_baseline_active", "cycle"}
    changes = {k: deepcopy(mistake[k]) for k in summaries if k in mistake}
    for name in summaries:
        if name in original_summary: mistake[name] = original_summary[name]
        else: mistake.pop(name, None)
    mistake["retests"][-1]["settled"] = False
    mistake["pending_settlement"] = {"session_id": p["session_id"], "changes": changes}
    return [put("mistake", p["mistake_id"], mistake)]


def _update_cycle(mistake, result):
    previous_status = mistake["status"]
    if previous_status == "aged":
        mistake["aged_success_streak"] = mistake.get("aged_success_streak", 0)+1 if result == "correct" else 0
        if mistake["aged_success_streak"] >= 2: mistake["status"] = "maintenance"
    else:
        if previous_status == "maintenance" and result != "correct":
            mistake.update(status="active", cycle_start=len(mistake["retests"])-1, reopen_count=mistake.get("reopen_count", 0)+1, legacy_cycle_baseline_active=False)
            if mistake.get("cycle") is not None: mistake["cycle"] += 1
        current = [row for row in mistake["retests"][mistake.get("cycle_start", 0):]
                   if row.get('settlement_status') != 'voided_before_settlement']
        baseline = mistake.get("legacy_cycle_baseline", {}) if mistake.get("legacy_cycle_baseline_active", True) else {}
        require(not baseline or baseline["cycle_start"] == mistake.get("cycle_start", 0), "RETEST_BASELINE_CONFLICT", "A historical baseline belongs only to its preserved cycle.")
        successes = baseline.get("successes", 0) + sum(x["result"] == "correct" for x in current)
        errors = baseline.get("failures", 0) + sum(x["result"] == "wrong" for x in current)
        attempts = baseline.get("attempts", 0) + len(current)
        streak = baseline.get("independent_streak", 0)
        for x in current:
            streak = streak + 1 if x["result"] == "correct" else 0
        mistake.update(independent_streak=streak, failed_retests=errors, cycle_attempts=attempts, cycle_successes=successes)
        if successes >= 3 and (errors == 0 or streak >= 2): mistake["status"] = "maintenance"
        elif attempts >= 6 or errors >= 3: mistake.update(status="aged", aged_success_streak=0)


def _credit_episode(state, row):
    if row.get('episode'):
        return row['episode']
    review = get(state, 'review', row['review_id'], False) if row.get('review_id') and not row.get('attempt_id') else {}
    attempt_id = row.get('attempt_id') or (review or {}).get('attempt_id')
    return {'kind': 'attempt', 'id': attempt_id, 'problem_id': row['problem_id']} if attempt_id and row.get('problem_id') else None


def _observed_credit(observed, *, recorded_target=None):
    """Use the same scoped judgment for registration, live queries and settlement."""
    vector = observed['effective_vector']
    assessment = observed['assessment'] or {}
    target = (vector or {}).get('retest_target')
    independent = target['independent'] if target else observed['independent']
    pending = []
    rejected = []
    if not assessment.get('effective') or not vector:
        (rejected if any(reason in {'historical', 'withdrawn'} for reason in observed['pending']) else pending).append('effective_assessment')
    else:
        verdict = (target or vector['result'])['verdict']
        if recorded_target and not target:
            pending.append('retest_target')
        elif recorded_target and any(target[key] != recorded_target[key] for key in
                                    ('plan_id', 'slot_index', 'mistake_id', 'first_episode')):
            rejected.append('target_changed')
        if target:
            pending.extend(target['missing'])
        if verdict not in {'correct', 'partial', 'incorrect'}:
            pending.append('actual_judgment')
        if independent not in {'verified', 'disproved'}:
            pending.append('help_or_completion_process')
        frozen = vector['reliability']['criterion_frozen_before_answer']
        if frozen != 'yes':
            (rejected if frozen == 'no' else pending).append('criterion_timing')
        exposure = vector['exposure']['kind']
        if exposure not in {'near_variant', 'far_transfer'}:
            (rejected if exposure in {'first', 'repeat'} else pending).append('variant_lineage')
        interference = vector['reliability']['interference']
        if interference != 'clean':
            (rejected if interference == 'affected' else pending).append('uncontaminated_answer')
    result = None
    if not (pending or rejected):
        result = {'correct': 'correct', 'incorrect': 'wrong', 'partial': 'partial'}[verdict] if independent == 'verified' else 'partial'
    credit = {'current_eligibility': 'ineligible' if rejected else 'unknown' if pending else 'eligible',
              'current_result': result, 'independent': independent, 'missing': list(dict.fromkeys(pending)),
              'reasons': rejected, 'difference_refs': observed['evidence_refs']}
    if target:
        credit.update(retest_target=deepcopy(target), judgment_ref=deepcopy(assessment['judgment_ref']))
    return credit


def credit_status(state, row, *, observed=None):
    episode = _credit_episode(state, row)
    if observed is None or observed.get('episode') != episode:
        observed = evidence.read_episode(state, episode)
    target = row.get('eligibility_basis', {}).get('retest_target')
    current = _observed_credit(observed, recorded_target=target)
    if target and row.get('review_sheet_id') and row['review_sheet_id'] not in eligible_review_sheet_ids(
            state, row['activity_id'], target['mistake_id'], row['variant_id'], episode=episode):
        current.update(current_eligibility='unknown', current_result=None,
                       missing=[*current['missing'], 'review_sheet_authorization'])
    return _with_settlement(row, current)


def _with_settlement(row, current):
    return {**current, 'recorded_result': row.get('recorded_result', row.get('result')),
            'settlement_status': row.get('settlement_status', 'settled' if row.get('settled') else 'pending')}


def credit_view(state, mistake_id, credit_id_or_legacy_index, *, observed=None):
    """Expose retained credit and current evidence without changing formal counts."""
    mistake = get(state, 'mistake', mistake_id, False)
    if not mistake:
        return None
    rows = mistake.get('retests', [])
    if type(credit_id_or_legacy_index) is int:
        row = rows[credit_id_or_legacy_index] if 0 <= credit_id_or_legacy_index < len(rows) else None
    else:
        row = next((item for item in rows if item.get('credit_id') == credit_id_or_legacy_index), None)
    if row is None:
        return None
    linked_episode = _credit_episode(state, row)
    basis = evidence.answer_basis(state, linked_episode)
    if basis is not None and basis['course_id'] != mistake.get('course_id'):
        return None
    status = credit_status(state, row, observed=observed if basis else None)
    if not _active_cause(state, mistake):
        status.update(current_eligibility='ineligible', current_result=None,
                      reasons=[*status['reasons'], 'cause_changed'])
    return {'mistake_id': mistake_id, 'credit_id': row.get('credit_id'), 'legacy_index': rows.index(row) if not row.get('credit_id') else None,
            'episode': linked_episode, 'source': row.get('source', 'legacy'),
            'settled_result': row.get('result') if status['settlement_status'] == 'settled' else None,
            'original_session_id': row.get('session_id'), 'happened_at': row.get('happened_at'), **status}


def credits_for_episode(state, episode, *, observed=None):
    """An evidence page may supply its own read_episode result from this snapshot."""
    basis = evidence.answer_basis(state, episode)
    if not basis or not basis['course_id']:
        return ()
    return tuple(credit_view(state, identity, row.get('credit_id') or index, observed=observed)
                 for identity, mistake in sorted(_objects(state, 'mistake')) if mistake.get('course_id') == basis['course_id']
                 for index, row in enumerate(mistake.get('retests', [])) if _credit_episode(state, row) == episode)


def _opening_drafts(state, plan_id, exercise):
    """Recover explicitly linked drafts in submission order, without occupying a slot."""
    drafts = {}
    for identity in exercise.get('attempt_ids', []):
        attempt = get(state, 'attempt', identity, False) or {}
        link = attempt.get('submission') or {}
        first = link.get('first_episode')
        if not first or link.get('plan_id') != plan_id:
            continue
        episode = {**first, 'id': identity}
        index = link['slot_index']
        if episode == first:
            drafts[index] = {'episode': first, 'score_episode': first}
        item = drafts.get(index)
        if item and item['episode'] == first:
            item['current_episode'] = episode
            if link.get('continues_first_attempt'):
                item['score_episode'] = episode
    return drafts


def _require_scored_target(state, request, target, episode, basis, mid, mistake):
    """A later correction, alternate solution or replacement request has no new credit."""
    plan_id, index = target['plan_id'], target['slot_index']
    plan = _read(state, request, 'retest_plan', plan_id)
    slot = _slot_index(plan, index)
    link = basis['parent'].get('submission') or {}
    require(plan['status'] != 'invalidated' and slot.get('mistake_id') == target['mistake_id'] == mid
            and link.get('plan_id') == plan_id and link.get('slot_index') == index
            and link.get('first_episode') == target['first_episode'], 'RETEST_BINDING',
            'Keep the frozen mistake, execution slot and first answer together.')
    for row in mistake['retests']:
        prior = row.get('eligibility_basis', {}).get('retest_target') or {}
        require(prior.get('first_episode') != target['first_episode']
                and (prior.get('plan_id'), prior.get('slot_index')) != (plan_id, index),
                'RETEST_DUPLICATE', 'This first attempt or frozen slot already has a formal result.')
    if plan.get('group_id'):
        item = next((row for row in plan['execution']['items'] if row['slot_index'] == index), None)
    else:
        exercise = _read(state, request, 'exercise', basis['activity_id'])
        item = _opening_drafts(state, plan_id, exercise).get(index)
    require(item and item['episode'] == target['first_episode'] and item.get('score_episode', item['episode']) == episode,
            'RETEST_BINDING', 'Only the scored draft of this first attempt can supply a formal result.')


def _formal_credit(state, request, p):
    fields(p, 'variant_id', 'session_id', 'happened_at')
    teacher = _teacher(request)
    mid = p['mistake_id']
    mistake = _read(state, request, 'mistake', mid)
    _require_cause(state, mistake)
    cid = mistake['course_id']
    source = p.get('source', 'session_formal')
    require(source in {'session_formal', 'in_class'}, 'RETEST_EVIDENCE', 'Name an actual formal-session or in-class source.')
    if source == 'in_class':
        fields(p, 'episode', 'judgment_ref', 'time_ref', 'attribution_reason')
        _text(p['attribution_reason'], 'attribution_reason')
        episode, ref = p['episode'], p['judgment_ref']
    else:
        fields(p, 'review_id', 'problem_id')
        review = _read(state, request, 'review', p['review_id'])
        episode = {'kind': 'attempt', 'id': review['attempt_id'], 'problem_id': p['problem_id']}
        ref = {'kind': 'review', 'id': p['review_id'], 'member': {'problem_id': p['problem_id']}}
    basis = evidence.answer_basis(state, episode)
    require(basis is not None and basis['course_id'] == cid and not basis['parent'].get('exam_id'),
            'RETEST_EVIDENCE', 'Use an actual non-exam answer from the same course.')
    first = ({'kind': 'attempt', 'id': mistake.get('original_attempt_id'), 'problem_id': mistake.get('problem_id')}
             if mistake.get('original_attempt_id') else {'kind': 'block', 'id': mistake.get('block_id'), 'response_id': mistake.get('response_id')})
    require(episode != first, 'RETEST_ORIGINAL_ANSWER', 'The original error is not its own retest.')
    shared = set()
    for _, submitted in evidence.submission_chain(state, episode, basis['parent']):
        link = submitted.get('submission') or {}
        shared.update((link['message_id'], fragment) for fragment in link.get('shared_fragments', ()))
    for _, owner in _objects(state, 'mistake'):
        require(not any(_credit_episode(state, row) == episode for row in owner['retests']), 'RETEST_DUPLICATE',
                'The same original answer already has formal attribution.')
        if shared:
            for row in owner['retests']:
                prior = _credit_episode(state, row)
                if not prior or prior.get('kind') != 'attempt':
                    continue
                earlier = get(state, 'attempt', prior['id'], False) or {}
                if earlier.get('activity_id') != basis['activity_id']:
                    continue
                for _, draft in evidence.submission_chain(state, prior, earlier):
                    previous_link = draft.get('submission') or {}
                    require((previous_link.get('message_id'), previous_link.get('fragment_id')) not in shared,
                            'RETEST_SHARED_REASONING', 'A shared argument cannot supply two independent credits.')
    require(not mistake.get('pending_settlement'), 'RETEST_PENDING_SETTLEMENT', 'Close or settle the preceding provisional result.')
    current = evidence.read_episode(state, episode)
    require(current['assessment'] and current['assessment']['effective'] and current['assessment']['judgment_ref'] == ref,
            'RETEST_EVIDENCE', 'Use the current reproducible assessment of this exact answer.')
    eligibility = _observed_credit(current)
    target = eligibility.get('retest_target')
    if target:
        _require_scored_target(state, request, target, episode, basis, mid, mistake)
    if eligibility['current_eligibility'] == 'ineligible':
        raise DomainError('RETEST_CREDIT_INELIGIBLE', 'This actual answer does not meet the requested formal standard.', {'reasons': eligibility['reasons']})
    if 'help_or_completion_process' in eligibility['missing']:
        raise DomainError('RETEST_ASSISTANCE_UNVERIFIED', 'Retain the observation or provide actual help and process evidence.', {'missing': eligibility['missing']})
    if eligibility['current_eligibility'] != 'eligible':
        raise DomainError('RETEST_CREDIT_FACTS_UNKNOWN', 'Retain the observation until the required formal facts are verified.',
                          {'missing': eligibility['missing']})
    variant = _read(state, request, 'variant', p['variant_id'])
    require(variant['mistake_id'] == mid and variant['activity_id'] == basis['activity_id']
            and (variant['problem_id'] == episode.get('problem_id') if episode['kind'] == 'attempt'
                 else basis['answer'].get('variant_id') == p['variant_id']),
            'RETEST_VARIANT', 'The original answer must bind the actual safety-checked variant.')
    require(all(variant.get('safety', {}).get(field) is True for field in ('self_solved', 'solvable', 'judgment_clear')),
            'RETEST_VARIANT', 'Retain the safety evidence of the actual controlled variant.')
    when = _timestamp(p['happened_at'])
    occurred = basis['occurred']
    require(basis['session_id'] == p['session_id'] and occurred.get('quality') in {'observed', 'reported'}
            and evidence._instant(occurred.get('at')) == when, 'RETEST_ATTRIBUTION',
            'Keep the actual session and sourced time of the original answer.')
    session = _read(state, request, 'session', p['session_id'])
    require(session['activity_id'] == basis['activity_id'] and session.get('course_id') == cid,
            'RETEST_ATTRIBUTION', 'The original answer belongs to this actual session.')
    closed = session.get('status') == 'closed'
    if source == 'in_class':
        tref = p['time_ref']
        found = evidence.resolve_ref(state, tref, course_id=cid)
        retained = evidence.resolve_ref(state, tref, usage='answer', episode=episode, course_id=cid)
        span = found.get('evidence', {})
        start = evidence._instant(span.get('started_at'))
        within = (tref.get('kind') == 'timespan' and span.get('session_id') == p['session_id']
                  and span.get('quality') in {'exact', 'estimated'} and start is not None
                  and isinstance(span.get('seconds'), (float, int)) and 0 <= (when - start).total_seconds() <= span['seconds'])
        require(retained['status'] == 'resolved' or within, 'RETEST_ATTRIBUTION', 'Cite the original recorded instant or its actual session span.')
    if not closed:
        _execution_context(state, request, p['session_id'])
    else:
        require(source == 'in_class', 'SESSION_CLOSED', 'Use the explicit historical in-class attribution path.')
        for recurrence in mistake.get('recurrences', []):
            previous_episode = _credit_episode(state, recurrence)
            previous_basis = evidence.answer_basis(state, previous_episode)
            last_time = evidence._instant(previous_basis['occurred'].get('at')) if previous_basis else None
            require(last_time is not None and last_time < when, 'RETEST_CREDIT_FACTS_UNKNOWN',
                    'An earlier-cycle observation cannot be inserted into closed formal statistics.')
    learning_date = student_learning_day(state, when)
    require(_legacy_retest_due(state, mistake, learning_date), 'RETEST_RECOVERY_DUE', 'Respect the preserved historical due condition.')
    counted = [row for row in mistake['retests'] if row.get('settlement_status') != 'voided_before_settlement']
    previous = counted[-1] if counted else None
    require((previous['session_id'] if previous else mistake.get('origin_session_id')) != p['session_id'],
            'RETEST_SPACING', 'Same-session repetition is not delayed retrieval.')
    if previous:
        require((when - _timestamp(previous['happened_at'])).total_seconds() >= 3 * 86400,
                'RETEST_SPACING', 'Formal retests are at least three days apart.')
    _require_fresh_retest(counted, variant['probe'], variant['surface_sha256'])
    if mistake['status'] == 'aged':
        fields(p, 'review_sheet_id')
        sheet = _read(state, request, 'aged_review', p['review_sheet_id'])
        require(sheet['status'] == 'authorized' and sheet['activity_id'] == basis['activity_id'] and mid in sheet['mistake_ids'],
                'AGED_REVIEW_SOURCE', 'Aged results belong to an authorized review sheet.')
        if target:
            require(p['review_sheet_id'] in eligible_review_sheet_ids(
                    state, basis['activity_id'], mid, p['variant_id'], episode=episode),
                    'AGED_REVIEW_SOURCE', 'Verify authorization for this exact variant before presentation.')
        require(not any(row.get('review_sheet_id') == p['review_sheet_id'] for row in counted),
                'AGED_REVIEW_DUPLICATE', 'Use at most one result per point and sheet.')
    result = eligibility['current_result']
    row = {'credit_id': request['request_id'], 'episode': deepcopy(episode), 'judgment_ref': deepcopy(ref),
           'source': source, 'eligibility_basis': eligibility, 'recorded_result': result, 'result': result,
           'recorded_ref': request['request_id'], 'teacher': teacher, 'activity_id': basis['activity_id'],
           'variant_id': p['variant_id'], 'session_id': p['session_id'], 'probe': variant['probe'],
           'surface_sha256': variant['surface_sha256'], 'happened_at': p['happened_at'], 'learning_date': learning_date,
           'verdict': current['effective_vector']['result']['verdict'], 'independent': eligibility['independent'] == 'verified',
           'review_sheet_id': p.get('review_sheet_id'), 'cycle': mistake.get('cycle'), 'settled': closed}
    if source == 'in_class':
        row.update(time_ref=deepcopy(p['time_ref']), attribution_reason=p['attribution_reason'])
    if episode['kind'] == 'attempt':
        row.update(attempt_id=episode['id'], problem_id=episode['problem_id'], review_id=ref['id'])
    mistake['retests'].append(row)
    if closed:
        _update_cycle(mistake, result)
    else:
        mistake['pending_settlement'] = {'session_id': p['session_id'], 'credit_id': row['credit_id']}
    return [put('mistake', mid, mistake)]

def _variant(state, request, p, action):
    fields(p, "variant_id"); _teacher(request)
    if action == "variant.create":
        if "problem_id" in p:
            require(isinstance(p["problem_id"], str) and bool(p["problem_id"].strip()), "INVALID_PROBLEM_ID", "Use a nonempty string for problem_id.")
        fields(p, "mistake_id", "activity_id", "problem_id", "probe", "body", "self_solution", "judgment_basis", "transformation", "safety")
        _new(state, "variant", p["variant_id"]); mistake = _read(state, request, "mistake", p["mistake_id"])
        _require_cause(state, mistake)
        activity, _ = _course_activity(state, request, p["activity_id"])
        require(activity["course_id"] == mistake["course_id"], "VARIANT_COURSE", "A controlled variant probes the original course knowledge point.")
        if evidence.rules5() and p.get('block_id'):
            block = _read(state, request, 'block', p['block_id'])
            require(block['activity_id'] == p['activity_id'] and p['body'] == block.get('body'),
                    'RETEST_VARIANT', 'The controlled block probe must be the actual prepared problem body.')
        require(p["probe"] in {"P1", "P2", "P3", "P4", "P5", "P6"}, "VARIANT_PROBE", "Use one of six recorded knowledge probes.")
        require(p["transformation"] in {"rephrase", "boundary", "example", "numbers", "condition", "context", "diagnose", "connect"}, "VARIANT_TRANSFORMATION", "Record the controlled transformation.")
        for name in ("body", "self_solution", "judgment_basis"): _text(p[name], name)
        safety = p["safety"]
        require(isinstance(safety, dict) and all(safety.get(k) is True for k in ("self_solved", "solvable", "judgment_clear")) and bool(safety.get("reference")), "VARIANT_SAFETY", "Retain complete self-solution and attributed solvability/judgment checks before use.")
        formal_retest = p.get("formal_retest", False)
        require(isinstance(formal_retest, bool), "INVALID_PAYLOAD", "formal_retest must be a boolean.")
        practice_only = p.get("practice_only", False)
        require(isinstance(practice_only, bool), "INVALID_PAYLOAD", "practice_only must be a boolean.")
        surface_sha256 = digest(p["body"])
        if formal_retest or (not practice_only and _has_pending_retest_slot(state, activity["course_id"], p["mistake_id"])):
            _require_fresh_retest(mistake.get("retests", []), p["probe"], surface_sha256)
        exercise = _read(state, request, "exercise", p["activity_id"], False)
        if exercise is None:
            require(activity["activity_type"] == "lesson", "NOT_PROBE_CARRIER", "A new knowledge probe carrier is attached to an existing Lesson only.")
            exercise = {"activity_id": p["activity_id"], "course_id": activity["course_id"], "carrier_kind": "lesson_probes", "problems": {}, "source_order": [], "supplemental_ids": [], "teaching_sequence": [], "assistance": [], "attempt_ids": [], "review_ids": []}
        require(p["problem_id"] not in exercise["problems"], "PROBLEM_EXISTS", "A variant cannot overwrite an original question.")
        problem = {"text": p["body"], "origin": "controlled_variant", "variant_id": p["variant_id"], "knowledge_key": mistake["knowledge_key"]}
        if formal_retest:
            problem["formal_retest"] = True
        exercise["problems"][p["problem_id"]] = problem
        exercise.setdefault("retest_ids", []).append(p["problem_id"]); exercise["teaching_sequence"].append(p["problem_id"])
        data = {**deepcopy(p), "surface_sha256": surface_sha256, "admitted_use": "daily", "provenance": deepcopy(request["actor"])}
        return [put("variant", p["variant_id"], data), put("exercise", p["activity_id"], exercise)]
    variant = _read(state, request, "variant", p["variant_id"])
    fields(p, "review_id")
    review = _read(state, request, "review", p["review_id"]); attempt = _read(state, request, "attempt", review["attempt_id"])
    require(not review.get("history_only") and not any(r.get("supersedes") == p["review_id"] for _, r in _objects(state, "review")), "VARIANT_TRIAL", "An uncertain or superseded historical judgment cannot admit a variant.")
    if evidence.rules5():
        trial = evidence.read_episode(state, {'kind': 'attempt', 'id': review['attempt_id'], 'problem_id': variant['problem_id']})
        independent = trial['independent'] == 'verified' and trial['effective_vector']['result']['verdict'] == 'correct'
    else:
        independent = any(x['problem_id'] == variant['problem_id'] and x['independent'] for x in review['ratings'])
    require(attempt['activity_id'] == variant['activity_id'] and independent,
            'VARIANT_TRIAL', 'An independent daily trial precedes informal quiz use.')
    require(not _unclosed_questions(state, variant["activity_id"]), "VARIANT_DISPUTED", "Resolve questions before advancing variant use.")
    variant.update(admitted_use="informal_quiz", trial_review_id=p["review_id"])
    return [put("variant", p["variant_id"], variant)]

def authorized_review_sheets(state, activity_id, mistake_id, variant_id, *, presented_at=None):
    """Snapshot actual authorizations at the ordered freeze or presentation step."""
    return {identity: version(state, 'aged_review', identity)
            for identity, sheet in _objects(state, 'aged_review')
            if sheet.get('status') == 'authorized' and sheet.get('activity_id') == activity_id
            and mistake_id in sheet.get('mistake_ids', []) and variant_id in sheet.get('variant_ids', [])
            and (presented_at is None or evidence._instant(sheet.get('as_of')) is not None
                 and evidence._instant(sheet['as_of']) <= _timestamp(presented_at))}


def eligible_review_sheet_ids(state, activity_id, mistake_id, variant_id, *, episode=None, criterion_id=None):
    """Return the same verified sheets for classroom recovery and formal credit."""
    basis = evidence.answer_basis(state, episode) if episode else None
    rid = basis['criterion_id'] if basis else criterion_id
    criterion = get(state, 'criterion', rid, False) if rid else {}
    variant = get(state, 'variant', variant_id, False) if variant_id else {}
    pid = episode.get('problem_id') if episode else (variant or {}).get('problem_id')
    from .retest_targets import target
    goal = target(criterion or {}, pid)
    if not goal:
        # Pre-rules11 and untargeted questions retain the original sheet scope.
        return [identity for identity, sheet in _objects(state, 'aged_review')
                if sheet.get('status') == 'authorized' and sheet.get('activity_id') == activity_id
                and mistake_id in sheet.get('mistake_ids', [])]
    if (goal['mistake_id'], goal['variant_id'], criterion['target_id']) != (mistake_id, variant_id, activity_id):
        return []
    plan = get(state, 'retest_plan', goal['plan_id'])
    if plan.get('group_id'):
        display = get(state, 'exercise', activity_id).get('presentations', {}).get(pid)
        if not display:
            return [] if episode else list(authorized_review_sheets(state, activity_id, mistake_id, variant_id))
        shown = display['presented_at']
        prior = display.get('authorized_review_sheet_versions', {})
    else:
        shown = (basis['parent'].get('submission') or {}).get('presented_at') if basis else None
        if episode and not shown:
            return []
        prior = dict(goal.get('authorized_review_sheet_versions', {}))
        started = (plan.get('execution') or {}).get('started') or {}
        opening = evidence._instant((started.get('occurred') or {}).get('at'))
        if opening and (not shown or opening <= _timestamp(shown)):
            prior.update(started.get('authorized_review_sheet_versions', {}).get(pid, {}))
    current = authorized_review_sheets(state, activity_id, mistake_id, variant_id, presented_at=shown)
    return [identity for identity, revision in current.items() if prior.get(identity) == revision]


def _opening_authorizations(state, plan_id, plan, aid):
    """A dated opening after criteria freeze may witness additional pre-display authorizations."""
    started = plan['execution']['started']
    occurred = started['occurred']
    if occurred['quality'] not in ('observed', 'reported') or not any(s['kind'] == 'aged' for s in plan['slots']):
        return
    exercise = get(state, 'exercise', aid, False) or {}
    for pid, rid in exercise.get('retest_criteria', {}).items():
        goal = get(state, 'criterion', rid)['retest_targets'][pid]
        if goal['plan_id'] != plan_id or plan['slots'][goal['slot_index']]['kind'] != 'aged':
            continue
        sheets = authorized_review_sheets(state, aid, goal['mistake_id'], goal['variant_id'],
                                          presented_at=occurred['at'])
        if sheets:
            started.setdefault('authorized_review_sheet_versions', {})[pid] = sheets


def _aged_review(state, request, p, action):
    if action == "aged_review.window": return _aged_window(state, request, p)
    fields(p, "sheet_id")
    if action == "aged_review.authorize":
        sheet = _read(state, request, "aged_review", p["sheet_id"])
        student = _student_choice(request, {"生成陈年复习卷", "确认复习卷", "generate review", "authorize review"})
        fields(p, "body_sha256")
        require(sheet["status"] == "proposed" and p["body_sha256"] == digest(sheet["proposal"]), "REVIEW_PROPOSAL_CHANGED", "Authorize the actual proposed review sheet.")
        sheet.update(status="authorized", decision=student)
        return [put("aged_review", p["sheet_id"], sheet)] + _use_aged_window(state, request, sheet, p["sheet_id"])
    fields(p, "activity_id", "variant_ids", "context_closure", "as_of")
    _new(state, "aged_review", p["sheet_id"]); activity, _ = _course_activity(state, request, p["activity_id"])
    profile = _read(state, request, "student", "current"); _timestamp(p["as_of"])
    ids = _list(p["variant_ids"], "variant_ids")
    require(len(ids) == len(set(ids)), "REVIEW_VARIANTS", "Each probe appears once in a sheet.")
    variants = [_read(state, request, "variant", i) for i in ids]; mistakes = [v["mistake_id"] for v in variants]
    require(len(mistakes) == len(set(mistakes)), "AGED_REVIEW_DUPLICATE", "Each sheet gives one independent result per knowledge point.")
    for variant in variants:
        mistake = _read(state, request, "mistake", variant["mistake_id"])
        require(variant["activity_id"] == p["activity_id"] and mistake["status"] == "aged" and mistake["course_id"] == activity["course_id"], "AGED_REVIEW_SOURCE", "Aged sheets draw solely from the course's current aged knowledge points.")
        _require_fresh_retest(mistake["retests"], variant["probe"], variant["surface_sha256"])
    _text(p["context_closure"], "related knowledge-cluster closure")
    estimates = p.get("estimated_minutes", {i: 6 if v["probe"] == "P6" else 3 for i, v in zip(ids, variants)})
    require(set(estimates) == set(ids), "REVIEW_TIMING", "Every probe needs an estimate of smooth correct-answer time.")
    for value in estimates.values(): _number(value, "estimated question time", .1)
    linked = sum(v["probe"] == "P6" for v in variants)
    require(len(ids) < 5 or linked in {len(ids)//5, math.ceil(len(ids)/5)}, "REVIEW_BALANCE", "About one in five probes connects nearby learned concepts.")
    minutes = math.ceil(sum(estimates.values())/.8/5)*5
    require(minutes <= 50, "REVIEW_SPLIT_REQUIRED", "This sheet exceeds 50 minutes; split its probes and recompute each sheet, never compress answer time.")
    mode = profile.get("aged_review_calendar", "suggest")
    require(mode in {"off", "suggest", "auto"}, "REVIEW_CALENDAR_MODE", "Choose off, suggest or explicitly authorized auto.")
    direct = request.get("actor", {}).get("role") == "student"
    if direct: decision = _student_choice(request, {"生成陈年复习卷", "generate review"})
    else:
        _teacher(request); decision = None
        require(mode != "off", "REVIEW_CALENDAR_OFF", "Calendar is off; wait for an actual student request.")
        fields(p, "window_id")
        window = _read(state, request, "aged_window", p["window_id"])
        require(window["status"] == "candidate" and not window.get("used_by") and window["course_id"] == activity["course_id"] and set(mistakes) <= set(window["eligible_mistake_ids"]), "REVIEW_WINDOW", "Automatic suggestions use the actual related learning-segment window.")
        if mode == "auto":
            require(profile.get("last_declaration", {}).get("role") == "student", "REVIEW_AUTO_UNAUTHORIZED", "Automatic generation needs the recorded student profile declaration.")
    proposal = {"activity_id": p["activity_id"], "course_id": activity["course_id"], "variant_ids": ids, "mistake_ids": mistakes, "context_closure": p["context_closure"], "estimated_minutes": estimates, "duration_minutes": minutes, "planning_accuracy": .8, "as_of": p["as_of"], "window_id": p.get("window_id")}
    sheet = {**proposal, "proposal": proposal, "status": "authorized" if direct or mode == "auto" else "proposed", "decision": decision, "calendar_mode": mode}
    return [put("aged_review", p["sheet_id"], sheet)] + (_use_aged_window(state, request, sheet, p["sheet_id"]) if sheet["status"] == "authorized" else [])

def _use_aged_window(state, request, sheet, sheet_id):
    if not sheet.get("window_id"): return []
    window = _read(state, request, "aged_window", sheet["window_id"])
    require(not window.get("used_by"), "REVIEW_WINDOW_USED", "The related closure window already produced an authorized sheet.")
    calendar = _read(state, request, "aged_calendar", sheet["course_id"], False) or {"course_id": sheet["course_id"], "reminded_windows": []}
    require(len(set(window["completed_segment_ids"])-set(calendar.get("last_sheet_segment_ids", []))) >= 3, "REVIEW_WINDOW_USED", "An equivalent named-segment window has already been consumed.")
    calendar.update(last_sheet_segment_ids=window["completed_segment_ids"], last_sheet_at=sheet["as_of"])
    window["used_by"] = sheet_id
    return [put("aged_window", sheet["window_id"], window), put("aged_calendar", sheet["course_id"], calendar)]

def _aged_window(state, request, p):
    fields(p, "window_id", "course_id", "as_of"); _teacher(request); _new(state, "aged_window", p["window_id"])
    _read(state, request, "course", p["course_id"])
    profile = _read(state, request, "student", "current")
    require(profile.get("aged_review_calendar", "suggest") != "off", "REVIEW_CALENDAR_OFF", "Do not proactively remind or suggest when this calendar is off.")
    cutoff = _timestamp(p["as_of"])
    calendar = _read(state, request, "aged_calendar", p["course_id"], False) or {"course_id": p["course_id"], "reminded_windows": [], "last_sheet_segment_ids": []}
    segments = [(i, s) for i, s in _objects(state, "learning_segment") if s["course_id"] == p["course_id"] and _timestamp(s["completed_at"]) <= cutoff]
    for ident, _ in segments: _read(state, request, "learning_segment", ident)
    new_segments = {i for i, _ in segments} - set(calendar.get("last_sheet_segment_ids", []))
    aged = [(i, m) for i, m in _objects(state, "mistake") if m.get("course_id") == p["course_id"] and m.get("status") == "aged" and not m.get("migration_requires_reconciliation") and _active_cause(state, m)]
    related = next((s for i, s in segments if i == p.get("related_segment_id")), None)
    eligible = [i for i, m in aged if related and m["knowledge_key"] in related["knowledge_keys"]]
    cutoff_day = student_learning_day(state, cutoff)
    start_day = student_learning_day(state, _timestamp(calendar["last_sheet_at"])) if calendar.get("last_sheet_at") else ""
    days = _learning_dates(state, p["course_id"], start_day, cutoff_day)
    cycle = len(days)//6; reminder_key = digest({"since": calendar.get("last_sheet_at"), "cycle": cycle})
    status = "candidate" if len(new_segments) >= 3 and eligible and p.get("related_segment_id") in new_segments else "reminder" if aged and cycle > 0 and reminder_key not in calendar["reminded_windows"] else "no_window"
    data = {"course_id": p["course_id"], "as_of": p["as_of"], "status": status, "completed_segment_ids": sorted(i for i, _ in segments), "new_segment_ids": sorted(new_segments), "learning_dates": days, "eligible_mistake_ids": eligible if status == "candidate" else [], "related_segment_id": p.get("related_segment_id"), "requires_related_closure": status != "candidate"}
    if status == "reminder": calendar["reminded_windows"].append(reminder_key)
    return [put("aged_window", p["window_id"], data), put("aged_calendar", p["course_id"], calendar)]

def _spotcheck_risk(state, course_id, mistake, last, now):
    key = mistake.get('knowledge_key')
    dimensions = knowledge_verification(state, course_id, key)['dimensions'] if key else {}
    completion = dimensions.get('independent_completion', {})
    counterevidence = any(dimensions.get(name, {}).get('counterevidence_refs')
                          for name in ('stability', 'understanding'))
    recurred = bool(mistake.get('recurrences'))
    independence = {row['independent'] for row in completion.get('observations', [])}
    # Legacy mistakes may link the actual answer without a longitudinal knowledge declaration.
    episode = ({'kind': 'attempt', 'id': mistake['original_attempt_id'], 'problem_id': mistake.get('problem_id')}
               if mistake.get('original_attempt_id') else
               {'kind': 'block', 'id': mistake['block_id'], 'response_id': mistake.get('response_id')}
               if mistake.get('block_id') else None)
    origin_time = None
    if episode and not any(row['episode'] == episode for row in completion.get('observations', [])):
        origin = evidence.read_episode(state, episode)
        if (origin['assessment'] or {}).get('effective'):
            vector = origin['effective_vector']
            counterevidence |= (vector['result']['verdict'] in {'incorrect', 'partial'} or
                                any(row['status'] == 'failed' for row in vector['understanding'].values()))
            independence.add(origin['independent'])
        occurred = (evidence.answer_basis(state, episode) or {}).get('occurred', {})
        if occurred.get('quality') in {'observed', 'reported'}:
            origin_time = occurred.get('at')
    dependence = not independence or bool(independence - {'verified'})
    last_observed = (completion.get('time_range') or [None])[-1]
    known_times = [value for stamp in (last_observed, origin_time, (last or {}).get('happened_at'))
                   if (value := evidence._instant(stamp)) is not None and value <= now]
    elapsed_days = (now - max(known_times)).days if known_times else None
    reasons = []
    if counterevidence:
        reasons.append('counterevidence')
    if recurred:
        reasons.append('recurrence')
    if 'disproved' in independence:
        reasons.append('assisted_or_dependence_observed')
    if not independence or 'unknown' in independence:
        reasons.append('independence_unknown')
    reasons.append('elapsed_unknown' if elapsed_days is None else 'elapsed_days')
    counter = counterevidence or recurred
    return {'score': 10000 * counter + 1000 * dependence + min(elapsed_days or 0, 999),
            'counter': counter, 'dependence': dependence, 'elapsed_days': elapsed_days,
            'reasons': reasons}


def due_mistakes(state, course_id, now):
    """Mistakes of this course due for a delayed retest at `now` (read-only; the rules retest.plan applies)."""
    day = student_learning_day(state, now)
    rows = []
    for ident, mistake in _objects(state, "mistake"):
        if mistake.get("course_id") != course_id or mistake.get("migration_requires_reconciliation") or mistake.get("status") not in ("active", "aged"):
            continue
        if not targeted(state, mistake):
            continue
        if not _legacy_retest_due(state, mistake, day):
            continue
        last = mistake.get("retests", [])[-1] if mistake.get("retests") else None
        if last and (now - _timestamp(last["happened_at"])).total_seconds() < 3 * 86400:
            continue
        rows.append({"id": ident, "status": mistake["status"], "knowledge_key": mistake.get("knowledge_key"),
                     "risk": _spotcheck_risk(state, course_id, mistake, last, now)})
    return sorted(rows, key=lambda row: (-row['risk']['score'], row['id']))

def class_start_gate(state, course):
    """Read-only class-start gate, using the same actual handling evidence as ticket.issue.

    A pending plan alone never satisfies it. Completion, an actual pause/skip or
    an explicitly sourced historical handling may carry across the same class.
    """
    if not _course_has_open_mistakes(state, course["id"]) or class_start_retest(state, course) == "when_due":
        return "not_required"
    sessions = [(i, s) for i, s in _objects(state, "session") if s.get("course_id") == course["id"] and s.get("status") == "active"]
    for sid, session in sessions:
        if _class_check_handled(state, None, sid, session):
            return "satisfied"
    return "required"

def _course_has_open_mistakes(state, course_id):
    course = get(state, 'course', course_id, False) or {}
    explicit = course.get('class_start_retest') == 'every_class'
    return any(m.get("course_id") == course_id and m.get("status") in ("active", "aged") and not m.get("migration_requires_reconciliation")
               and targeted(state, m, opening=True, explicit=explicit) for _, m in _objects(state, "mistake"))

def _retest_policy(state, request, p):
    """The learner chooses the class-start check for themselves or for one course (DEV13b-2)."""
    fields(p, "scope", "id", "policy")
    decision = require_student(request)
    require(p["scope"] in ("student", "course"), "RETEST_POLICY_SCOPE", "Set it for the learner or for one course.")
    allowed = RETEST_POLICIES + (("inherit",) if p["scope"] == "course" else ())
    require(p["policy"] in allowed, "RETEST_POLICY", "Choose every_class or when_due; a course may also inherit.")
    kind = "student" if p["scope"] == "student" else "course"
    data = _read(state, request, kind, p["id"])
    if p["policy"] == "inherit":
        data.pop("class_start_retest", None)
    else:
        data["class_start_retest"] = p["policy"]
    data["class_start_retest_decision"] = decision
    return [put(kind, p["id"], data)]

def _retest_skip(state, request, p):
    """The learner's explicit choice to skip today's check; it opens only this session's ticket gate (DEV13b-1)."""
    fields(p, "session_id")
    decision = require_student(request)
    session = _read(state, request, "session", p["session_id"])
    require(session.get("status") == "active", "SESSION_CLOSED", "Only an active session can record this choice.")
    require(not session.get("retest_decision"), "RETEST_DECIDED", "This session already has its check decision.")
    session["retest_decision"] = {"choice": "skip", "decision": decision}
    return [put("session", p["session_id"], session)]

def _retest_plan(state, request, p):
    if 'goals' in p or 'group_id' in p:
        from .daily_retest import plan_course
        return plan_course(state, request, p)
    fields(p, "plan_id", "session_id", "as_of", "seed")
    _teacher(request); _new(state, "retest_plan", p["plan_id"])
    session, activity, course = _execution_context(state, request, p["session_id"]) if evidence.rules5() else _context(state, request, p["session_id"])
    plans = _objects(state, "retest_plan")
    if session.get("class_session_id") or any(
            plan.get("claimed_session_id") == p["session_id"] and plan.get("status") != "invalidated"
            for _, plan in plans):
        require(not _class_check_handled(state, request, p["session_id"], session), "RETEST_CLASS_HANDLED",
                "This actual class already handled its opening check; do not create a duplicate.")
        anchor = _class_anchor(p["session_id"], session)
        session_metadata = dict(_objects(state, "session"))
        for ident, existing in plans:
            if existing.get("course_id") != session["course_id"] or existing.get("status") == "invalidated":
                continue
            previous_id = existing.get("claimed_session_id", existing.get("session_id"))
            previous = session_metadata.get(previous_id)
            if previous and _class_anchor(previous_id, previous) == anchor:
                _read(state, request, "session", previous_id)
                _read(state, request, "retest_plan", ident)
                raise DomainError("RETEST_CLASS_ALREADY_PLANNED", "Reuse the existing opening-check plan for this actual class.", {"plan_id": ident})
    as_of = _timestamp(p["as_of"]); rng = random.Random(str(p["seed"]))
    # DEV13c-5 #4 (13b F5): the check is for the day this session started; without a recorded start, its first check fixes it.
    anchor = session.get("learning_day") or next((student_learning_day(state, _timestamp(x["as_of"])) for _, x in sorted(
        plans, key=lambda row: version(state, "retest_plan", row[0])) if x.get("session_id") == p["session_id"] and x.get("as_of")), None)
    require(anchor is None or student_learning_day(state, as_of) == anchor, "RETEST_AS_OF_DAY",
            "as_of must be the actual current time on this session's learning day (learner's zone and cutoff).")
    if evidence.rules10():
        for identity, existing in plans:
            if (existing.get("course_id") == session["course_id"] and existing.get("status") != "invalidated"
                    and existing.get("session_id") == p["session_id"] and not existing.get('group_id')):
                raise DomainError("RETEST_CLASS_ALREADY_PLANNED", "Reuse the existing opening-check plan.",
                                  {"plan_id": identity, "status": existing.get("status")})
    due = []; aged = []
    for ident, mistake in _objects(state, "mistake"):
        if mistake.get("course_id") != activity["course_id"] or mistake.get("migration_requires_reconciliation"): continue
        if not targeted(state, mistake, opening=True, explicit=course.get('class_start_retest') == 'every_class'): continue
        last = mistake.get("retests", [])[-1] if mistake.get("retests") else None
        if not _legacy_retest_due(state, mistake, student_learning_day(state, as_of)): continue
        if last and (last["session_id"] == p["session_id"] or (as_of-_timestamp(last["happened_at"])).total_seconds() < 3*86400): continue
        if mistake["status"] == "active": due.append((ident, last and last["result"] == "wrong"))
        elif mistake["status"] == "aged": aged.append(ident)
    rng.shuffle(due); due.sort(key=lambda x: not x[1]); rng.shuffle(aged)
    completed = [(i, a) for i, a in _objects(state, "activity") if a.get("course_id") == activity["course_id"] and a.get("status") == "completed"]
    completed.sort(key=lambda x: version(state, "activity", x[0]), reverse=True)
    recent_ids = {i for i, _ in completed[:4]}; far_ids = {i for i, _ in completed[5:]}
    candidates = [(i, c) for i, c in _objects(state, "checkpoint") if c.get("status") == "confirmed"]
    recent = [i for i, c in candidates if c.get("activity_id") in recent_ids]
    far = [i for i, c in candidates if c.get("activity_id") in far_ids]
    rng.shuffle(recent); rng.shuffle(far)
    slots = ([{"kind": "coverage_recent", "checkpoint_id": recent[0]}] if recent else []) + ([{"kind": "coverage_far", "checkpoint_id": far[0]}] if far else [])
    slots += [{"kind": "active_mistake", "mistake_id": i} for i, _ in due[:8]]
    slots += [{"kind": "aged", "mistake_id": aged[0]}] if aged else []
    return [put("retest_plan", p["plan_id"], {"session_id": p["session_id"], "session_ids": [p["session_id"]], "course_id": activity["course_id"], "as_of": p["as_of"], "seed": str(p["seed"]), "slots": slots, "status": "pending" if slots else "complete", "missing_coverage": [k for k, found in (("recent", recent), ("far", far)) if not found], "results": []})]

def _execution_slots(plan):
    return plan.get("claimed_slot_indices", range(len(plan["slots"])))


def _pending_slots(plan):
    consumed = {row["slot_index"] for row in plan["results"]}
    return [index for index in _execution_slots(plan) if index not in consumed]


def claim_pending(state, request, *, session_id, session):
    """Take the unhandled slots of an explicitly selected closed-session plan."""
    plan_id = request["payload"]["retest_plan_id"]
    plan = _read(state, request, "retest_plan", plan_id)
    if plan.get('group_id'):
        execution = plan.get('execution') or {}
        require(plan['course_id'] == session['course_id'] and execution.get('activity_id') == session['activity_id']
                and execution.get('status') == 'paused', 'RETEST_EXECUTION_STATE',
                'Resume the existing paused group in its actual exercise.')
        previous = _read(state, request, 'session', execution['current_session_id'])
        require(previous.get('status') == 'closed', 'RETEST_SESSION', 'The last participating session is still open.')
        decision = require_student(request)
        execution.update(current_session_id=session_id, status='running')
        execution['transitions'].append({'action': 'retest.resume', 'session_id': session_id,
                                         'class_session_id': _class_anchor(session_id, session), 'decision': decision})
        plan['session_ids'].append(session_id)
        plan['status'] = 'pending'
        return [put('retest_plan', plan_id, plan)]
    require(plan["status"] == "pending", "RETEST_STATE", "Select a pending opening-check plan.")
    require(plan["course_id"] == session["course_id"], "RETEST_COURSE", "The selected plan belongs to a different course.")
    previous_id = plan.get("claimed_session_id", plan["session_id"])
    previous = _read(state, request, "session", previous_id)
    require(previous["status"] == "closed", "RETEST_SESSION", "The selected plan's previous session is still active.")
    execution = plan.get("execution")
    assessed = set()
    if execution is not None:
        if execution["current_session_id"] != previous_id:
            participating = _read(state, request, "session", execution["current_session_id"])
            require(participating["status"] == "closed", "RETEST_SESSION", "The execution's participating session is still active.")
        assessed = _assessed_slots(state, execution, drafts=_opening_progress(state, plan_id, execution))
    remaining = [index for index in _pending_slots(plan) if index not in assessed]
    if not remaining:
        session["retest_claim"] = {"plan_id": plan_id, "status": "no_remaining"}
        return []

    if execution is not None:
        plan.setdefault("execution_history", []).append(plan.pop("execution"))
    plan.setdefault("session_ids", [plan["session_id"]]).append(session_id)
    plan.update(claimed_session_id=session_id, claimed_slot_indices=remaining, pending_slots=remaining)
    return [put("retest_plan", plan_id, plan)]


def cancel(state, request, payload):
    fields(payload, "plan_id", "reason")
    decision = require_student(request)
    _text(payload["reason"], "cancellation reason")
    plan_id = payload["plan_id"]
    plan = _read(state, request, "retest_plan", plan_id)
    require(plan["status"] == "pending", "RETEST_STATE", "Cancel an unfinished pending plan.")
    plan.update(status="invalidated",
                cancellation={"reason": payload["reason"], "decision": decision, "is_skip": False})
    return [put("retest_plan", plan_id, plan)]


def _retest_invalidate_duplicate(state, request, p):
    fields(p, "plan_id", "original_plan_id", "session_id", "reason")
    decision = require_student(request)
    session = _read(state, request, "session", p["session_id"])
    plan = _read(state, request, "retest_plan", p["plan_id"])
    original = _read(state, request, "retest_plan", p["original_plan_id"])
    require(p["plan_id"] != p["original_plan_id"], "RETEST_DUPLICATE_IDENTITY", "Name the earlier original check.")
    require(plan.get("status") == "pending" and not plan.get("results"), "RETEST_HAS_RESULTS", "Only an unused pending duplicate may be invalidated.")
    require(original.get("status") != "invalidated", "RETEST_ORIGINAL_PLAN_INVALID", "The original plan remains valid history.")
    require(plan.get("session_id") == p["session_id"], "RETEST_SESSION", "The duplicate belongs to the named technical session.")
    original_session = _read(state, request, "session", original["session_id"])
    require(original_session["activity_id"] == session["activity_id"] and
            _class_anchor(original["session_id"], original_session) == _class_anchor(p["session_id"], session),
            "CLASS_IDENTITY", "First bind both technical sessions to the same actual class.")
    require(original["session_id"] != p["session_id"], "RETEST_DUPLICATE_IDENTITY",
            "This correction is for a duplicate introduced by a technical session transition.")
    plan.update(status="invalidated", invalidation={"reason": p["reason"], "original_plan_id": p["original_plan_id"],
                "class_session_id": _class_anchor(p["session_id"], session), "decision": decision, "is_skip": False})
    return [put("retest_plan", p["plan_id"], plan)]

def _retest_progress(state, request, p, action):
    fields(p, "plan_id")
    plan = _read(state, request, "retest_plan", p["plan_id"])
    require(plan["status"] != "invalidated", "RETEST_STATE", "This plan has been invalidated.")
    if plan.get("claimed_session_id"):
        require(plan.get("execution") is not None, "RETEST_EXECUTION_STATE", "Start the check in the session that claimed it.")
    if evidence.rules5() and plan.get("execution") and action in {"retest.pause", "retest.resume"}:
        return _execution_transition(state, request, p, plan, action)
    if evidence.rules5() and plan.get('execution') and action == 'retest.result':
        _consume_execution_result(state, request, p, plan)
        return [put('retest_plan', p['plan_id'], plan)]
    require(plan["status"] != "complete", "RETEST_COMPLETE", "The completed check remains historical.")
    if action == "retest.pause":
        student = _student_choice(request, {"分两段", "暂停抽查", "split", "pause checks"})
        require(plan["status"] == "pending", "RETEST_STATE", "Only a pending check can pause.")
        plan.update(status="paused", pause_decision=student)
    elif action == "retest.resume":
        fields(p, "session_id")
        student = _student_choice(request, {"继续抽查", "resume checks"})
        _, activity, _ = _context(state, request, p["session_id"])
        require(plan["status"] == "paused", "RETEST_STATE", "Resume a paused plan.")
        require(activity["course_id"] == plan["course_id"], "RETEST_COURSE", "Resume the remaining slots in the same course.")
        plan.update(status="pending", resume_decision=student)
        if p["session_id"] not in plan["session_ids"]: plan["session_ids"].append(p["session_id"])
    else:
        fields(p, "slot_index", "review_id", "problem_id")
        _teacher(request)
        index = p["slot_index"]
        require(plan["status"] == "pending", "RETEST_STATE", "Record formal consumption in a pending plan.")
        require(type(index) is int and 0 <= index < len(plan["slots"]), "RETEST_SLOT", "Name an actual check slot.")
        require(not any((x.get("review_id"), x.get("problem_id")) == (p["review_id"], p["problem_id"]) for x in plan["results"]),
                "RETEST_DUPLICATE", "The same answer cannot fill two slots.")
        require(not any(x["slot_index"] == index for x in plan["results"]), "RETEST_SLOT_OCCUPIED", "This slot already has another result.")
        review = _read(state, request, "review", p["review_id"])
        require(not review.get("history_only") and not any(r.get("supersedes") == p["review_id"] for _, r in _objects(state, "review")), "REVIEW_SUPERSEDED", "Use a current reproducible judgment.")
        attempt = _read(state, request, "attempt", review["attempt_id"])
        require(attempt.get("session_id") in plan["session_ids"], "RETEST_SESSION", "The actual answer must belong to a session running these slots.")
        _, activity, _ = _context(state, request, attempt["session_id"])
        require(activity["course_id"] == plan["course_id"], "RETEST_COURSE", "A result belongs to the course being checked.")
        ratings = [x for x in review["ratings"] if x["problem_id"] == p["problem_id"]]
        require(len(ratings) == 1, "RETEST_PROBLEM", "Use the actually reviewed problem.")
        rating = ratings[0]; slot = plan["slots"][index]
        if slot["kind"] in {"active_mistake", "aged"}:
            mistake = _read(state, request, "mistake", slot["mistake_id"])
            require(any(x["review_id"] == p["review_id"] and x["problem_id"] == p["problem_id"] for x in mistake["retests"]), "RETEST_NOT_RECORDED", "Formal mistake validation precedes slot consumption.")
        else:
            exercise = _read(state, request, "exercise", attempt["activity_id"])
            problem = exercise["problems"][p["problem_id"]]
            require(slot["checkpoint_id"] in problem.get("coverage_checkpoint_ids", []), "RETEST_COVERAGE_BINDING", "The probe must be bound to this checkpoint before the answer.")
            if rating["verdict"] in {"incorrect", "partial"} and rating["evidence_class"] != "polluted":
                fields(p, "mistake_id"); mistake = _read(state, request, "mistake", p["mistake_id"])
                references = [{"review_id": mistake.get("review_id"), "problem_id": mistake.get("problem_id")}]+mistake.get("recurrences", [])
                require(any(x["review_id"] == p["review_id"] and x["problem_id"] == p["problem_id"] for x in references), "RETEST_ERROR_NOT_RECOVERED", "Recover the observed coverage error under its course knowledge key.")
        plan["results"].append({"slot_index": index, "review_id": p["review_id"], "problem_id": p["problem_id"], "rating": deepcopy(rating)})
        if len(plan["results"]) == len(plan["slots"]): plan["status"] = "complete"
    plan["pending_slots"] = _pending_slots(plan)
    return [put("retest_plan", p["plan_id"], plan)]


def _execution_context(state, request, session_id, *, allow_pending_close=False):
    session, activity, course = _context(state, request, session_id, ready=False, allow_pending_close=allow_pending_close)
    cursor = _read(state, request, 'cursor', session['activity_id'], False) or {}
    require(cursor.get('cloud_anchor', {}).get('status') != 'pending_mapping', 'CLOUD_ANCHOR_PENDING',
            'Map the pending position before opening a check.')
    if session.get('readiness') == 'ready':
        return _context(state, request, session_id, allow_pending_close=allow_pending_close)
    return session, activity, course


def _old_sources(state, refs, session, course_id):
    sources = evidence._assert_refs(state, refs, course_id=course_id)
    if session.get('readiness') == 'ready':
        return
    require(all(row['ref']['kind'] in {'checkpoint', 'mistake', 'variant', 'page', 'source'} for row in sources),
            'RETEST_EXECUTION_SOURCE_UNVERIFIED', 'Before scanning a new Scope, use only verified prior learning sources.')
    scope = get(state, 'scope', session['scope_id'], False) if session.get('scope_id') else {}
    scoped_pages = set((scope or {}).get('page_ids', []))
    for row in sources:
        ref, source = row['ref'], row['evidence']
        kind = ref['kind']
        if kind == 'checkpoint':
            known = source.get('status') == 'confirmed' and source.get('activity_id') != session.get('activity_id')
        elif kind == 'mistake':
            known = bool(source.get('original_attempt_id') or source.get('response_id')) and source.get('origin_session_id') != session.get('session_id')
        elif kind == 'variant':
            mistake = get(state, 'mistake', source.get('mistake_id'), False) if source.get('mistake_id') else None
            known = bool(mistake and (mistake.get('original_attempt_id') or mistake.get('response_id')))
        elif kind == 'page':
            known = ref['id'] not in scoped_pages and source.get('verification', {}).get('status') == 'verified'
        else:
            # A registered document alone does not establish that an actual prior page was read.
            known = False
        require(known, 'RETEST_EXECUTION_SOURCE_UNVERIFIED', 'An actual verified prior source is required before new-page scan.')


def _slot_index(plan, index):
    require(type(index) is int and 0 <= index < len(plan.get('slots', [])),
            'RETEST_EXECUTION_SLOT', 'Name a slot in the actual check plan.')
    return plan['slots'][index]


def _matches_slot(state, plan, slot, episode, basis):
    if episode['kind'] == 'block':
        if slot.get('checkpoint_id'):
            cp = get(state, 'checkpoint', slot['checkpoint_id'], False)
            return bool(cp and cp.get('block_id') == episode['id'])
        return any(row.get('fact_type') == 'knowledge_link' and row['claim'].get('knowledge_key') ==
                   (get(state, 'mistake', slot.get('mistake_id'), False) or {}).get('knowledge_key')
                   for row in evidence.active_declarations(basis['parent'], episode))
    exercise = get(state, 'exercise', basis['activity_id'], False) or {}
    problem = exercise.get('problems', {}).get(episode['problem_id'], {})
    if slot.get('checkpoint_id'):
        return slot['checkpoint_id'] in problem.get('coverage_checkpoint_ids', [])
    variant = get(state, 'variant', problem['variant_id'], False) if problem.get('variant_id') else None
    return bool(variant and variant.get('mistake_id') == slot.get('mistake_id') and variant.get('problem_id') == episode['problem_id'])


def _opening_problem_context(state, request, plan_id, session_id, problem_ids, activity_id=None, *, prior=None):
    """Bind old-source answers or help to actual unfinished opening-check slots."""
    session, activity, course = _execution_context(state, request, session_id)
    plan = _read(state, request, 'retest_plan', plan_id)
    execution = plan.get('execution') or {}
    require(plan.get('status') != 'invalidated' and execution.get('status') == 'running'
            and execution.get('current_session_id') == session_id and plan.get('course_id') == session.get('course_id'), 'RETEST_EXECUTION_STATE',
            'Submit opening-check evidence only in the actual participating session.')
    _old_sources(state, execution.get('scope_refs'), {**session, 'session_id': session_id}, plan['course_id'])
    used = {row['slot_index'] for row in execution.get('items', [])}
    aid = activity_id or session['activity_id']
    exercise = _read(state, request, 'exercise', aid)
    if prior and len(problem_ids) == 1:
        previous = evidence.answer_basis(state, prior)
        link = (previous['parent'].get('submission') or {}) if previous else {}
        if (link.get('first_episode') and link.get('plan_id') == plan_id and previous['activity_id'] == aid
                and prior.get('problem_id') == problem_ids[0]):
            # After binding, a correction still concerns its original problem.
            used.discard(link['slot_index'])
    current_scope = get(state, 'scope', session['scope_id'], False) if session.get('scope_id') else {}
    current_pages = set((current_scope or {}).get('page_ids', []))
    for problem_id in problem_ids:
        require(problem_id in exercise['problems'], 'PROBLEM_MISSING', 'Unknown opening-check problem.')
        problem = exercise['problems'][problem_id]
        if session.get('readiness') != 'ready':
            pages = {problem.get('page_id'), problem.get('source_page_id'),
                     *(ref.get('page_id') for ref in problem.get('source_refs', []) if isinstance(ref, dict))}
            require(not pages & current_pages, 'SOURCE_SCAN_REQUIRED', 'An opening probe based on a current page needs current source scan.')
        # This is a matching selector, not a fabricated answer or episode record.
        episode = {'kind': 'attempt', 'problem_id': problem_id}
        eligible = [i for i in _execution_slots(plan) if i not in used and
                    _matches_slot(state, plan, plan['slots'][i], episode, {'activity_id': aid})]
        require(len(eligible) == 1, 'RETEST_EXECUTION_SLOT', 'Bind each old question to its single unfinished check slot.')
        if session.get('readiness') != 'ready':
            slot = plan['slots'][eligible[0]]
            source = ({'kind': 'checkpoint', 'id': slot['checkpoint_id']} if slot.get('checkpoint_id')
                      else {'kind': 'mistake', 'id': slot['mistake_id']})
            _old_sources(state, [source], {**session, 'session_id': session_id}, plan['course_id'])
        used.add(eligible[0])
    return session, activity, course


def submission_context(state, request, p, session_id, answers):
    """Permit explicit old-source check answers without opening new-page teaching."""
    if not evidence.rules5() or not p.get('retest_plan_id'):
        return _context(state, request, session_id, allow_pending_close=evidence.rules10())
    return _opening_problem_context(state, request, p['retest_plan_id'], session_id,
                                    [a['problem_id'] for a in answers], p['activity_id'], prior=p.get('prior_episode'))


def help_context(state, request, p):
    """Keep ordinary help gates; only explicitly scoped old checks bypass scanning."""
    if evidence.rules10():
        session = _read(state, request, 'session', p['session_id'])
        exercise = _read(state, request, 'exercise', session['activity_id'], False) or {}
        binding = exercise.get('presentations', {}).get(p['problem_id'])
        if binding:
            from .daily_retest import method_context
            require(p.get('retest_plan_id', binding['plan_id']) == binding['plan_id']
                    and method_context(state, session['course_id'], session_id=p['session_id'],
                                       problem_id=p['problem_id'])['allowed'],
                    'RETEST_BINDING', 'Help must concern this displayed problem in its original daily group.')
            return _execution_context(state, request, p['session_id'])
        require(p['problem_id'] not in exercise.get('prepared_retests', {}) and exercise.get('purpose') != 'retest',
                'RETEST_NOT_PRESENTED', 'A draft is not the learner’s current problem.')
    if not evidence.rules5() or not p.get('retest_plan_id'):
        return _context(state, request, p['session_id'])
    return _opening_problem_context(state, request, p['retest_plan_id'], p['session_id'], [p['problem_id']])


def _consume_execution_result(state, request, p, plan):
    _teacher(request)
    fields(p, 'slot_index')
    execution = plan['execution']
    slot = _slot_index(plan, p['slot_index'])
    require(execution['status'] == 'running', 'RETEST_EXECUTION_STATE', 'Record formal consumption during the actual running check.')
    row = next((item for item in execution['items'] if item['slot_index'] == p['slot_index']), None)
    require(row is not None, 'RETEST_NOT_RECORDED', 'Link the actual execution answer before formal consumption.')
    _execution_context(state, request, execution['current_session_id'] if plan.get('group_id') else row['session_id'])
    if plan.get('group_id'):
        require(p['slot_index'] in _assessed_slots(state, execution), 'FEEDBACK_PENDING',
                'The latest drafts need feedback before formal consumption.')
    scored_episode = row.get('score_episode', row['episode'])
    observed = evidence.read_episode(state, scored_episode)
    assessment = observed['assessment'] or {}
    require(assessment.get('effective'), 'RETEST_EVIDENCE', 'Use a current reproducible judgment.')
    ref = assessment['judgment_ref']
    if 'review_id' in p:
        require(ref['kind'] == 'review' and ref['id'] == p['review_id'] and ref['member']['problem_id'] == p.get('problem_id'),
                'RETEST_EVIDENCE', 'Use the current review for this same slot.')
    require(not any(item.get('slot_index') == p['slot_index'] for item in plan['results']), 'RETEST_SLOT_OCCUPIED', 'The slot already has a result.')
    _check_slot_consumption(state, scored_episode)
    result = {'slot_index': p['slot_index'], 'episode': deepcopy(scored_episode), 'judgment_ref': ref}
    if slot['kind'] in {'active_mistake', 'aged'}:
        mistake = _read(state, request, 'mistake', slot['mistake_id'])
        credit = next((item for item in mistake['retests'] if _credit_episode(state, item) == scored_episode and
                       item.get('settlement_status') != 'voided_before_settlement'), None)
        require(credit is not None, 'RETEST_NOT_RECORDED', 'Formal mistake validation precedes slot consumption.')
        target = credit.get('eligibility_basis', {}).get('retest_target')
        if target:
            require((target['plan_id'], target['slot_index']) == (p['plan_id'], p['slot_index']), 'RETEST_BINDING',
                    'This formal credit belongs to a different frozen slot.')
            _require_cause(state, mistake)
            current = credit_status(state, credit, observed=observed)
            require(current['current_eligibility'] == 'eligible', 'RETEST_NOT_RECORDED',
                    'Recheck the changed evidence before counting this formal result.')
        if credit.get('credit_id'):
            result['credit_ref'] = {'kind': 'mistake', 'id': slot['mistake_id'], 'member': {'credit_id': credit['credit_id']}}
    elif observed['effective_vector']['result']['verdict'] in {'incorrect', 'partial'}:
        fields(p, 'mistake_id')
        mistake = _read(state, request, 'mistake', p['mistake_id'])
        origins = [mistake, *mistake.get('recurrences', [])]
        require(any((item.get('review_id'), item.get('problem_id')) == (ref['id'], ref['member'].get('problem_id'))
                    if ref['kind'] == 'review' else item.get('block_id') == ref['id'] and item.get('response_id') == ref['member']['response_id']
                    for item in origins), 'RETEST_ERROR_NOT_RECOVERED', 'Recover the actual coverage error under its knowledge point.')
    plan['results'].append(result)
    plan['pending_slots'] = _pending_slots(plan)
    if not plan['pending_slots']:
        plan['status'] = 'complete'


def _check_slot_consumption(state, episode):
    for _, plan in _objects(state, 'retest_plan'):
        require(not any(_credit_episode(state, item) == episode for item in plan.get('results', [])),
                'RETEST_DUPLICATE', 'The same original answer was already consumed by a slot.')


def _execution_transition(state, request, p, plan, action):
    execution = plan['execution']
    require(execution['status'] == ('running' if action == 'retest.pause' else 'paused'),
            'RETEST_EXECUTION_STATE', 'Pause a running check or resume a paused one.')
    decision = require_student(request)
    if action == 'retest.resume':
        fields(p, 'session_id')
    session_id = p.get('session_id') or execution['current_session_id']
    session, _, _ = _execution_context(state, request, session_id)
    require(session['course_id'] == plan['course_id'], 'RETEST_COURSE', 'The resumed check belongs to this course.')
    if plan.get('group_id'):
        require(execution['activity_id'] == session['activity_id'], 'RETEST_EXECUTION_STATE',
                'Resume the original retest without moving its questions or attempts.')
    actual_class = _class_anchor(session_id, session)
    if actual_class != session_id:
        anchor = _read(state, request, 'session', actual_class)
        require(anchor['activity_id'] == session['activity_id'] and anchor.get('course_id') == plan['course_id'],
                'RETEST_EXECUTION_STATE', 'The participating session has an actual bound class.')
    if action == 'retest.pause':
        require(session_id == execution['current_session_id'], 'RETEST_EXECUTION_STATE', 'Pause the actual running session.')
        execution['status'] = 'paused'
        if plan['status'] != 'complete':
            plan['status'] = 'paused'
    else:
        execution['status'] = 'running'
        if plan['status'] != 'complete':
            plan['status'] = 'pending'
        if session_id not in plan['session_ids']:
            plan['session_ids'].append(session_id)
    execution['current_session_id'] = session_id
    execution['transitions'].append({'action': action, 'session_id': session_id, 'class_session_id': actual_class, 'decision': decision,
                                     'occurred': evidence._checked_occurrence(state, p.get('occurred'), plan['course_id'])})
    return [put('retest_plan', p['plan_id'], plan)]


def plan_execution(state, request, p):
    fields(p, 'plan_id')
    action = request['action']
    plan = _read(state, request, 'retest_plan', p['plan_id'])
    cid = plan['course_id']
    execution = plan.get('execution')
    require(plan["status"] != "invalidated", "RETEST_STATE", "This plan has been invalidated.")
    if action == 'retest.execution.start':
        if plan.get('group_id'):
            from .daily_retest import start
            return start(state, request, p, plan)
        fields(p, 'session_id', 'purpose', 'scope_refs', 'presentation_ref', 'occurred')
        teacher = _teacher(request)
        require(execution is None and (plan['status'] == 'pending' or not plan['slots'] and plan['status'] == 'complete'),
                'RETEST_EXECUTION_STATE', 'Start a valid planned opening check once.')
        session, _, _ = _execution_context(state, request, p['session_id'])
        claimed_id = plan.get('claimed_session_id')
        if claimed_id:
            require(p['session_id'] == claimed_id, 'RETEST_EXECUTION_STATE', 'Start the remaining slots in the session that claimed them.')
            anchor = _class_anchor(claimed_id, session)
        else:
            original = _read(state, request, 'session', plan['session_id'])
            anchor = _class_anchor(plan['session_id'], original)
        require(session['course_id'] == cid and _class_anchor(p['session_id'], session) == anchor,
                'RETEST_EXECUTION_STATE', 'The opening belongs to the plan’s actual class.')
        if plan['slots'] or p['scope_refs']:
            _old_sources(state, p['scope_refs'], {**session, 'session_id': p['session_id']}, cid)
        _text(p['purpose'], 'check purpose')
        evidence._assert_refs(state, [p['presentation_ref']], course_id=cid)
        if p['session_id'] not in plan['session_ids']:
            plan['session_ids'].append(p['session_id'])
        plan['execution'] = {'schema_version': 1, 'class_session_id': anchor, 'status': 'running',
                             'purpose': p['purpose'], 'scope_refs': deepcopy(p['scope_refs']),
                             'current_session_id': p['session_id'], 'items': [], 'exceptions': [], 'transitions': [],
                             'started': {'session_id': p['session_id'], 'presentation_ref': deepcopy(p['presentation_ref']),
                                         'occurred': evidence._checked_occurrence(state, p['occurred'], cid), 'actor': teacher}}
        if evidence.rules11():
            _opening_authorizations(state, p['plan_id'], plan, session['activity_id'])
    else:
        require(execution is not None, 'RETEST_EXECUTION_STATE', 'Start the actual execution before recording it.')
        if action == 'retest.execution.record' and plan.get('group_id'):
            require(any(row['slot_index'] == p.get('slot_index') and row['episode'] == p.get('episode')
                        for row in execution['items']), 'RETEST_BINDING',
                    'Daily slots are assigned only by submitting an answer to an actual displayed problem.')
        if action == 'retest.execution.exception.resolve':
            _resolve_execution_exception(state, request, p, plan, execution)
        elif action == 'retest.execution.record':
            _execution_record(state, request, p, plan, execution)
        else:
            _execution_end(state, request, p, plan, execution)
    return [put('retest_plan', p['plan_id'], plan)]


def daily_score_matches(state, plan_id, plan, index, first, scored):
    """Trace the actual draft chain to the displayed slot, including rules10 originals."""
    from .retest_targets import attempt_chain
    if type(index) is not int or not 0 <= index < len(plan.get('slots', [])):
        return False
    binding = plan['slots'][index].get('binding') or {}
    if (binding.get('plan_id'), binding.get('slot_index')) != (plan_id, index):
        return False
    for episode, basis in attempt_chain(state, scored):
        link = basis['parent'].get('submission') or {}
        if (basis['session_id'] not in plan.get('session_ids', []) or basis['course_id'] != plan.get('course_id')
                or basis['activity_id'] != binding.get('activity_id') or basis['criterion_id'] != binding.get('criterion_id')
                or episode['problem_id'] != binding.get('problem_id') or link.get('first_episode', first) != first
                or (link.get('plan_id'), link.get('slot_index')) != (plan_id, index)):
            return False
        if episode == first:
            return link.get('relation') == 'first' and not link.get('prior_episode')
        if link.get('relation') not in ('supplement', 'replace') or not link.get('continues_first_attempt'):
            return False
    return False


def _execution_record(state, request, p, plan, execution):
    fields(p, 'session_id', 'slot_index', 'episode', 'source_refs')
    teacher = _teacher(request)
    require(execution['status'] == 'running' and p['session_id'] == execution['current_session_id'],
            'RETEST_EXECUTION_STATE', 'Use the active participating check session.')
    session, _, _ = _execution_context(state, request, p['session_id'])
    slot = _slot_index(plan, p['slot_index'])
    require(p['slot_index'] in _execution_slots(plan), 'RETEST_EXECUTION_SLOT', 'Use a slot in this execution’s claimed remainder.')
    basis = evidence.answer_basis(state, p['episode'])
    resumed = basis and basis['session_id'] != p['session_id']
    daily_exception = evidence.rules11() and plan.get('group_id') and p.get('exception') is not None
    require(basis and basis['course_id'] == plan['course_id'] and (not resumed or daily_exception),
            'EPISODE_REF_MISMATCH', 'Retain the actual answer and its original check session.')
    require(_matches_slot(state, plan, slot, p['episode'], basis), 'RETEST_EXECUTION_SLOT',
            'Bind the actual probe to this slot’s knowledge point or checkpoint.')
    evidence._assert_refs(state, p['source_refs'], course_id=plan['course_id'])
    _old_sources(state, execution['scope_refs'], {**session, 'session_id': p['session_id']}, plan['course_id'])
    rows = execution['items']
    existing = next((row for row in rows if row['slot_index'] == p['slot_index']), None)
    if daily_exception and 'score_episode' in p:
        require(p['score_episode'] == existing.get('score_episode', existing['episode']),
                'RETEST_BINDING', 'Use the scored draft retained for this daily slot.')
    link = basis['parent'].get('submission') or {}
    scored = p['episode']
    if resumed:
        require(existing['session_id'] == basis['session_id'] and p['session_id'] in plan['session_ids']
                and session['course_id'] == plan['course_id']
                and session['activity_id'] == execution['activity_id'] == basis['activity_id'],
                'EPISODE_REF_MISMATCH', 'Use the original daily group and its current session.')
        scored = existing.get('score_episode', existing['episode'])
        require(daily_score_matches(state, p['plan_id'], plan, p['slot_index'], p['episode'], scored),
                'RETEST_BINDING', 'Keep the first answer and scored draft of the same displayed daily problem.')
    elif link.get('first_episode'):
        require((link.get('plan_id'), link.get('slot_index')) == (p['plan_id'], p['slot_index']),
                'RETEST_BINDING', 'Keep this answer in its original execution and slot.')
        if plan.get('group_id'):
            scored = existing.get('score_episode', existing['episode'])
        else:
            exercise = _read(state, request, 'exercise', basis['activity_id'])
            draft = _opening_drafts(state, p['plan_id'], exercise).get(p['slot_index'])
            require(draft and draft['score_episode'] == scored, 'RETEST_BINDING',
                    'Link the scored draft of the original check, not another submission.')
    judged = evidence.read_episode(state, scored)
    if resumed or (link.get('first_episode') and not plan.get('group_id')):
        require((judged['assessment'] or {}).get('effective'), 'RETEST_EVIDENCE',
                'Wait for the formal assessment before binding the scored answer.')
    if p.get('judgment_ref') is not None:
        require(judged['assessment'] and judged['assessment']['effective'] and judged['assessment']['judgment_ref'] == p['judgment_ref'],
                'EPISODE_REF_MISMATCH', 'Use the current actual judgment of this answer.')
    if existing is not None:
        require(existing['episode'] == p['episode'], 'RETEST_SLOT_OCCUPIED', 'This execution slot already has another original answer.')
        if (resumed or p.get('judgment_ref')) and existing.get('judgment_ref') is None:
            existing['judgment_ref'] = deepcopy(judged['assessment']['judgment_ref'])
    else:
        require(not any(row['episode'] == p['episode'] for row in rows), 'RETEST_DUPLICATE', 'The same answer cannot fill two slots.')
        rows.append({'slot_index': p['slot_index'], 'episode': deepcopy(p['episode']), 'session_id': p['session_id'],
                     'source_refs': deepcopy(p['source_refs']), 'judgment_ref': deepcopy(p.get('judgment_ref')), 'actor': teacher})
    if p.get('exception') is not None:
        issue = p['exception']
        fields(issue, 'id', 'code', 'evidence_refs')
        _text(issue['id'], 'exception id'); _text(issue['code'], 'actual reason code')
        evidence._assert_refs(state, issue['evidence_refs'], course_id=plan['course_id'])
        require(not any(row['id'] == issue['id'] for row in execution['exceptions']),
                'RETEST_EXECUTION_SLOT', 'Exception identity already exists.')
        exception = {**deepcopy(issue), 'slot_index': p['slot_index'], 'episode': deepcopy(p['episode']), 'status': 'open'}
        if resumed or link.get('first_episode'):
            exception['score_episode'] = deepcopy(scored)
        if resumed:
            exception.update(session_id=p['session_id'], judgment_ref=deepcopy(judged['assessment']['judgment_ref']))
        execution['exceptions'].append(exception)


def _execution_end(state, request, p, plan, execution):
    fields(p, 'session_id', 'mode', 'occurred', 'end_ref')
    require(execution['status'] in {'running', 'paused'} and execution['current_session_id'] == p['session_id'],
            'RETEST_EXECUTION_STATE', 'End the actual running or paused check.')
    _execution_context(state, request, p['session_id'])
    cid = plan['course_id']
    evidence._assert_refs(state, [p['end_ref']], course_id=cid)
    require(p['mode'] in {'all_done', 'ended_early'}, 'RETEST_EXECUTION_STATE', 'Use the actual ending mode.')
    assessed = _assessed_slots(state, execution, drafts=_opening_progress(state, p['plan_id'], execution))
    remaining = [i for i in _execution_slots(plan) if i not in assessed]
    decision = None
    if p['mode'] == 'all_done':
        _teacher(request)
        require(not remaining, 'RETEST_EXECUTION_STATE', 'Every slot must have an actual answer and current judgment.')
        if plan.get('group_id'):
            from .feedback import obligations
            facts = obligations(state, execution['activity_id'])
            issued = {slot['binding']['problem_id'] for slot in plan['slots']}
            require(not any(row['problem_id'] in issued for row in facts['pending'] + facts['unresolved']),
                    'FEEDBACK_PENDING', 'Review all submissions for these goals before finishing the group.')
            plan['status'] = 'complete'
            plan['pending_slots'] = []
    else:
        decision = require_student({**request, 'actor': p.get('student', request.get('actor'))})
    next_position = p.get('next_position')
    if next_position is not None:
        fields(next_position, 'ref', 'student')
        require_student({**request, 'actor': next_position['student']})
        evidence._assert_refs(state, [next_position['ref']], course_id=cid)
    execution['status'] = 'ended'
    execution['ended'] = {'session_id': p['session_id'], 'mode': p['mode'], 'remaining_slots': remaining,
                          'occurred': evidence._checked_occurrence(state, p['occurred'], cid),
                          'end_ref': deepcopy(p['end_ref']), 'decision': decision, 'next_position': deepcopy(next_position)}


def _opening_progress(state, plan_id, execution):
    """A scored opening answer can still have several separate follow-ups awaiting feedback."""
    if not evidence.rules11() or execution.get('schema_version') != 1:
        return {}
    session = get(state, 'session', execution['current_session_id'], False) or {}
    aid = session.get('activity_id')
    exercise = get(state, 'exercise', aid, False) if aid else None
    drafts = _opening_drafts(state, plan_id, exercise or {})
    if drafts:
        from .feedback import obligations
        facts = obligations(state, aid)
        pending = {row['problem_id'] for row in facts['pending'] + facts['unresolved']}
        for draft in drafts.values():
            draft['feedback_pending'] = draft['episode']['problem_id'] in pending
    return drafts


def _assessed_slots(state, execution, *, drafts=None):
    pending = set()
    if execution.get('schema_version') == 2:
        from .feedback import obligations
        facts = obligations(state, execution['activity_id'])
        pending = {row['problem_id'] for row in facts['pending'] + facts['unresolved']}
    return {row['slot_index'] for row in execution.get('items', [])
            if row['episode'].get('problem_id') not in pending and
            not (drafts or {}).get(row['slot_index'], {}).get('feedback_pending') and
            (evidence.read_episode(state, row.get('current_episode', row['episode'])).get('assessment') or {}).get('effective')}


def _resolve_execution_exception(state, request, p, plan, execution):
    fields(p, 'exception_id', 'resolution', 'evidence_refs', 'reason')
    teacher = _teacher(request)
    row = next((item for item in execution['exceptions'] if item['id'] == p['exception_id']), None)
    require(row and row['status'] == 'open', 'RETEST_EXECUTION_SLOT', 'Name an open exception on this check.')
    _text(p['reason'], 'exception reason')
    evidence._assert_refs(state, p['evidence_refs'], course_id=plan['course_id'])
    disposition = p['resolution']
    require(disposition in {'no_credit', 'unknown', 'link_credit', 'later_retest'},
            'RETEST_EXECUTION_STATE', 'Choose a factual exception outcome.')
    resolution = {'resolution': disposition, 'evidence_refs': deepcopy(p['evidence_refs']), 'reason': p['reason'], 'actor': teacher}
    if disposition == 'later_retest':
        resolution['student'] = require_student({**request, 'actor': p.get('student')})
    elif disposition == 'link_credit':
        fields(p, 'credit_ref')
        slot = _slot_index(plan, row['slot_index'])
        ref = p['credit_ref']
        credit = evidence.resolve_ref(state, ref, course_id=plan['course_id'])
        item = next(item for item in execution['items'] if item['slot_index'] == row['slot_index'])
        scored = item.get('score_episode', item['episode']) if row.get('score_episode') else row['episode']
        require(credit['status'] == 'resolved' and ref.get('kind') == 'mistake' and ref['id'] == slot.get('mistake_id')
                and _credit_episode(state, credit['evidence']) == scored and credit['evidence'].get('settled') is True,
                'RETEST_NOT_RECORDED', 'Link the same settled formal credit for this exact answer and slot.')
        require(not any(result.get('slot_index') == row['slot_index'] for result in plan['results']),
                'RETEST_SLOT_OCCUPIED', 'The slot already has a result.')
        _check_slot_consumption(state, scored)
        plan['results'].append({'slot_index': row['slot_index'], 'episode': deepcopy(scored), 'credit_ref': deepcopy(ref)})
        plan['pending_slots'] = _pending_slots(plan)
        if not plan['pending_slots'] and plan['status'] != 'paused':
            plan['status'] = 'complete'
        resolution['credit_ref'] = deepcopy(ref)
    row.update(status='resolved', disposition=resolution)


def _execution_details(state, plan_id, plan, results):
    """Return the retained binding and the current evidence separately for each claimed slot."""
    execution = plan['execution']
    bindings = {item['slot_index']: item for item in execution['items']}
    drafts = _opening_progress(state, plan_id, execution)
    assessed = _assessed_slots(state, execution, drafts=drafts)
    details = []
    for index in _execution_slots(plan):
        slot = plan['slots'][index]
        draft = drafts.get(index, {})
        item = bindings.get(index, draft)
        episode = item.get('episode')
        scored = item.get('score_episode', episode)
        current = draft.get('current_episode', item.get('current_episode', episode))
        observed = evidence.read_episode(state, scored) if scored else {}
        assessment = observed.get('assessment') or {}
        if draft and not draft['feedback_pending'] and assessment.get('effective') and draft['score_episode'] == scored:
            assessed.add(index)
        vector = observed.get('effective_vector') or {}
        result = vector['result'] if assessment.get('effective') else {}
        credit = None
        mid = slot.get('mistake_id')
        if mid and scored:
            mistake = get(state, 'mistake', mid, False) or {}
            for n, row in enumerate(mistake.get('retests', [])):
                if _credit_episode(state, row) == scored:
                    credit = credit_view(state, mid, n, observed=observed)
                    break
        details.append({'slot_index': index, 'mistake_id': mid, 'recorded': index in bindings,
                        'episode': episode, 'first_episode': draft.get('episode', episode),
                        'score_episode': scored, 'current_episode': current,
                        'assessed': index in assessed, 'judgment_ref': assessment.get('judgment_ref') if result else None,
                        'score': result.get('score'), 'max_score': result.get('max_score'),
                        'verdict': result.get('verdict'), 'independent': observed.get('independent'),
                        'retest_target': vector.get('retest_target') if result else None,
                        'plan_result': results.get(index), 'credit': credit,
                        'exceptions': [row for row in execution['exceptions'] if row['slot_index'] == index]})
    return details


def _execution_score(plan, details):
    scores = {str(row['slot_index']): row['score'] for row in details if row['score'] is not None}
    complete = len(scores) == len(details) and all(row['assessed'] for row in details)
    maximum = plan.get('total_score')
    if maximum is None and all(row['max_score'] is not None for row in details):
        maximum = sum(row['max_score'] for row in details)
    earned = sum(scores.values()) if complete else None
    return {'max_score': maximum, 'pass_score': plan.get('pass_score'), 'earned': earned, 'slot_scores': scores,
            'passed': earned >= plan['pass_score'] if complete and plan.get('pass_score') is not None else None}


def execution_view(state, plan_id):
    plan = get(state, 'retest_plan', plan_id, False)
    if plan is None:
        return None
    execution = plan.get('execution')
    results = {row['slot_index']: row for row in plan.get('results', [])}
    result = {'plan_id': plan_id, 'class_session_id': None, 'status': 'unknown', 'planned_count': len(plan['slots']),
              'answered_count': None, 'assessed_count': None, 'pending_slots': _pending_slots(plan),
              'remaining_assessment_slots': None, 'slots_without_result': _pending_slots(plan),
              'credit_counts': {'consumed': len(results),
                                'coverage': sum(bool(plan['slots'][i].get('checkpoint_id')) for i in results)},
              'open_exceptions': [], 'resolved_exceptions': [], 'slot_details': [], 'next_position': None}
    if execution:
        details = _execution_details(state, plan_id, plan, results)
        credits = [item['credit'] for item in details if item['credit']]
        active = [row for row in credits if row['settlement_status'] in {'pending', 'settled'}]
        successes = [item for item in details if item['verdict'] == 'correct']
        result['credit_counts'].update(registered=len(active),
                                       pending=sum(row['settlement_status'] == 'pending' for row in credits),
                                       settled=sum(row['settlement_status'] == 'settled' for row in credits),
                                       voided=sum(row['settlement_status'] == 'voided_before_settlement' for row in credits),
                                       independent_correct=sum(record['independent'] == 'verified' for record in successes),
                                       assisted_correct=sum(record['independent'] == 'disproved' for record in successes))
        for outcome in ('correct', 'partial', 'wrong'):
            result['credit_counts']['recorded_' + outcome] = sum(row['recorded_result'] == outcome for row in credits)
            result['credit_counts']['settled_' + outcome] = sum(row['settled_result'] == outcome for row in credits)
        result.update(class_session_id=execution['class_session_id'], status=execution['status'],
                      answered_count=sum(bool(row['episode']) for row in details),
                      assessed_count=sum(row['assessed'] for row in details),
                      remaining_assessment_slots=[row['slot_index'] for row in details if not row['assessed']],
                      score=_execution_score(plan, details), slot_details=details,
                      open_exceptions=[deepcopy(row) for row in execution['exceptions'] if row['status'] == 'open'],
                      resolved_exceptions=[deepcopy(row) for row in execution['exceptions'] if row['status'] == 'resolved'],
                      next_position=deepcopy((execution.get('ended') or {}).get('next_position')))
        if execution.get('ended'):
            result['ended'] = deepcopy(execution['ended'])
        if plan.get('group_id'):
            result['pending_slots'] = list(result['remaining_assessment_slots'])
            result['unissued_slots'] = [i for i, slot in enumerate(plan['slots']) if not slot.get('presented_at')]
            result['group_id'] = plan['group_id']
    if evidence.rules10():
        affected = []
        for index, slot in enumerate(plan['slots']):
            mid = slot.get('mistake_id')
            mistake = get(state, 'mistake', mid, False) if mid else None
            if mistake and not _active_cause(state, mistake):
                affected.append(index)
        if affected:
            result['changed_cause_slots'] = affected
            result['pending_slots'] = [i for i in result['pending_slots'] if i not in affected]
            if execution:
                result['remaining_assessment_slots'] = [i for i in result['remaining_assessment_slots'] if i not in affected]
    if plan['status'] == 'invalidated':
        result['status'] = 'invalidated'
    return result
