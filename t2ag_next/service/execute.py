"""Dispatch and commit a named action through the Journal boundary."""
from copy import copy

from t2ag_next.core.model import DomainError, require
from t2ag_next.domains.governance import rules as governance
from .registry import ACTION_OWNERS


def dispatch(state, request):
    # Campaign envelopes no longer stop learner writes (REL-030 §3.3); a stale
    # campaign_id on a request is ignored. Weak legacy mutations stay refused.
    governance.validate_dispatch(state, request)
    module = ACTION_OWNERS.get(request.get("action"))
    require(module is not None, "UNKNOWN_ACTION", "Use a registered, unambiguous domain action.")
    return module.plan(state, request)


def _apply_for_receipt(store, request, planner):
    """Retain the planner's private snapshot only for new classroom receipts."""
    from .navigation import ASSESSMENT_RECEIPTS, EXERCISE_RECEIPTS
    from t2ag_next.domains.course.episode_evidence import rules11
    steps = request["payload"]["steps"] if request["action"] == "__journal_batch__" else (request,)
    capture_actions = EXERCISE_RECEIPTS | ASSESSMENT_RECEIPTS if rules11() else EXERCISE_RECEIPTS
    if not any(step["action"] in capture_actions for step in steps):
        return store.apply(request, planner), None

    basis = None

    def capture(state, submitted):
        nonlocal basis
        basis = state
        return planner(state, submitted)

    result = store.apply(request, capture)
    # Replay skips planning. Never substitute a later read for the committed revision.
    if result["replayed"] or basis is None:
        return result, None
    # Preserve the snapshot's version lookup when checking a step's premises.
    snapshot = copy(basis)
    snapshot["objects"] = dict(basis["objects"])
    store._apply_effects(snapshot, result["effects"], result["revision"])
    return result, snapshot


def execute(instance, request, *, telemetry=None):
    from t2ag_next.service import Journal
    from t2ag_next import action_registry
    from t2ag_next.core.instance_layout import request_stream, registered_stream_paths
    stream = "transactions"
    try:
        require(isinstance(request, dict), 'INVALID_REQUEST', 'A named action request must be an object.')
        governance.validate_dispatch(None, request)
        require(request.get("action") in ACTION_OWNERS, "UNKNOWN_ACTION", "Use a registered domain action.")
        if action_registry.CURRENT >= 6:
            stream = request_stream(request)
            if stream == "governance":
                require(stream in registered_stream_paths(instance, include_missing=True),
                        "LEGACY_READ_ONLY", "Split the legacy instance offline before governance writes.")
        if request.get("action") == "bridge.configure":
            require(request.get("payload", {}).get("instance_id") == Journal(instance).validate()["instance_id"], "BRIDGE_INSTANCE_IDENTITY", "Bridge identity must be this actual local instance.")
        result, snapshot = _apply_for_receipt(Journal(instance, stream=stream), request, dispatch)
        result["stream"] = stream
    except DomainError as error:
        error.response = {**error_response(error, request=request), "stream": stream}
        raise
    if telemetry is not None and not result.get("replayed"):
        from .batch_dispatch import _append_telemetry
        result["telemetry"] = _append_telemetry(instance, telemetry, request["request_id"])
    try:
        return _saved_result(instance, request, result, snapshot=snapshot)
    except DomainError as error:
        error.response = {**error_response(error, request=request, write_status='committed'),
                          'learner': {'saved': True},
                          'next_action': 'The action is saved. Repair only the failed reader; do not submit another action.'}
        raise


def _saved_result(instance, request, result, *, batch_steps=(), snapshot=None):
    # No broad doctor or cache refresh in this critical path. The complete domain
    # transition and journal publication have already been checked under the lock.
    result["persistence"] = "committed"
    neutral = request.get("action") in {"after_class.append", "inquiry.append", "dialogue.bind"}
    result["learner"] = {"saved": True, "message": "Dialogue saved." if neutral else "Progress saved."}
    result["readable_pages"] = {"status": "not_requested", "refreshed": False}
    committed_steps = list(batch_steps) if batch_steps else ([request] if not result.get("replayed") else [])
    # Use only committed effects and the submitted steps, including on replay.
    from t2ag_next.domains.course.learning import OPEN_GATES, _gate_judgment
    from .state_queries import _has_identified_response
    effects = result.get("effects", [])
    # Report only the recorded comparison. A replay never claims to have
    # re-opened today's source, and an ordinary evidence reference is not proof.
    originals = [{"id": e["id"], "version": result["revision"],
                  "comparison": e["data"].get("original_check", {"status": "unverified"})}
                 for e in effects if e["kind"] == "thought"]
    if originals:
        result["original_checks"] = originals
    blocks = {e["id"]: e["data"] for e in effects if e["kind"] == "block"}
    for effect in effects:
        if effect["kind"] != "cursor" or not effect["data"].get("judgement"):
            continue
        cursor = effect["data"]
        block_id = cursor.get("block_id")
        if cursor.get("waiting_for") not in OPEN_GATES and request.get("action") == "__journal_batch__":
            # Closing a revisit returns the cursor to another block. Attribute a
            # grade made in this batch to its own block, never to that return point.
            grade = cursor["judgement"]
            origin = grade.get("vector", {}).get("episode", {}).get("id")
            if origin and any(step["action"] in {"comprehension.assess", "comprehension.record",
                                                 "comprehension.correct", "comprehension.recover"}
                              and step["payload"].get("block_id") == origin
                              and step["payload"].get("response_id") == grade.get("response_id")
                              for step in request["payload"]["steps"]):
                block_id = origin
        block = blocks.get(block_id)
        if not block or (block.get("status") == "deferred" and cursor.get("waiting_for") not in OPEN_GATES):
            continue
        if not _has_identified_response(cursor, block):
            continue
        judgment = _gate_judgment(cursor, block)
        if judgment and all(judgment.get(k) == cursor["judgement"].get(k) for k in ("criterion_id", "response_id")):
            result["learner"]["judgement"] = judgment
            break
    if request.get("action") == "attempt.submit":
        attempt = next((e["data"] for e in result.get("effects", []) if e["kind"] == "attempt"), None)
        exercise = next((e["data"] for e in result.get("effects", []) if e["kind"] == "exercise"), {})
        if attempt:
            variant_ids = [answer["problem_id"] for answer in attempt.get("answers", [])
                           if exercise.get("problems", {}).get(answer["problem_id"], {}).get("variant_id")]
            if variant_ids:
                missing = [name for name in ("session_id", "submitted_at") if not attempt.get(name)]
                result["retest_attribution"] = {"attempt_id": request["payload"]["attempt_id"],
                    "activity_id": attempt["activity_id"], "problem_ids": variant_ids,
                    "purpose": "formal" if any(exercise["problems"][pid].get("formal_retest") for pid in variant_ids) else "practice_or_unspecified",
                    "session_id": attempt.get("session_id"), "submitted_at": attempt.get("submitted_at"),
                    "missing": missing, "formal_retest_counted": False,
                    "next_action": "If this answer is intended for a formal retest, use the retained original answer and actual session/time. "
                                   "Missing attribution stays unknown; do not invent a timestamp or resubmit the answer to gain credit."}
    if request.get('action') == 'gov.maintenance.complete':
        from t2ag_next.projections.views import write_governance
        try:
            result['readable_pages'] = write_governance(instance)
            result['readable_pages'].setdefault('status', 'complete' if result['readable_pages'].get('ok') else 'failed')
        except (DomainError, OSError) as error:
            result['readable_pages'] = {'ok': False, 'status': 'failed', 'code': getattr(error, 'code', 'VIEW_IO'),
                'message': str(error), 'details': getattr(error, 'details', None), 'retry': 'notebook --governance'}
        result['learner'] = {'saved': True, 'message': 'Maintenance saved.'}
        result['next_session_hint'] = 'Maintenance saved. Open a clean new chat conversation before resuming or starting a classroom session.'
    elif any(step.get('action') == 'session.close' for step in committed_steps):
        from t2ag_next.service import Journal
        from t2ag_next.projections.views import refresh_on_session_close
        closed_session = next((e['data'] for e in result.get('effects', []) if e['kind'] == 'session'), {})
        course_id = closed_session.get('course_id')
        if not course_id and closed_session.get('activity_id'):
            try:
                snap = Journal(instance).read_state()
                act_row = snap.get('objects', {}).get(f"activity/{closed_session['activity_id']}", {})
                course_id = (act_row.get('data') or {}).get('course_id')
            except (DomainError, OSError):
                course_id = None
        try:
            refreshed = refresh_on_session_close(instance, course_id=course_id)
            result['readable_pages'] = {**refreshed, 'refreshed': True, 'status': 'partial' if refreshed.get('ok') else 'failed'}
        except (DomainError, OSError) as error:
            result['readable_pages'] = {'ok': False, 'refreshed': False, 'status': 'failed',
                'code': getattr(error, 'code', 'VIEW_IO'), 'message': str(error),
                'details': getattr(error, 'details', None), 'retry': 'notebook'}
    sync_steps = [step for step in committed_steps
                  if step.get('action') == 'question.answer' and (step.get('payload') or {}).get('sync_to_handout') is True]
    if sync_steps:
        from t2ag_next.projections.lesson_log import export_lesson_log
        q_effects = {e['id']: e['data'] for e in result.get('effects', []) if e['kind'] == 'question'}
        target_qids = [qid for step in sync_steps if (qid := (step.get('payload') or {}).get('question_id')) in q_effects]
        activity_ids = list(dict.fromkeys(aid for qid in target_qids if (aid := q_effects[qid].get('activity_id'))))
        for aid in activity_ids:
            try:
                exported = export_lesson_log(instance, aid)
                synced_map = exported.get('synced_answers') or {}
                matched = {qid: synced_map[qid] for qid in target_qids if qid in synced_map}
                first = next(iter(matched.values()), {})
                result['handout_sync'] = {
                    'ok': True, 'activity_id': aid, 'path': exported.get('path'),
                    'line': first.get('line'), 'body_line': first.get('body_line'),
                    'synced_answers': matched,
                }
            except (DomainError, OSError) as error:
                warning = {'ok': False, 'status': 'failed', 'activity_id': aid,
                           'code': getattr(error, 'code', 'LESSON_LOG_IO'), 'message': str(error),
                           'details': getattr(error, 'details', None), 'retry': f'lesson-export {aid}'}
                result['handout_sync'] = warning
                result['projection_warning'] = warning
    from .navigation import ASSESSMENT_RECEIPTS, EXERCISE_RECEIPTS, after_commit
    if snapshot is not None and any(step["action"] in EXERCISE_RECEIPTS for step in committed_steps):
        from t2ag_next.domains.course.exercise_continuation import decide
        # A batch spanning activities has no single pickup target.
        activities = {row["data"]["activity_id"] for row in effects
                      if row["kind"] in {"exercise", "attempt", "study_note"} and row["data"].get("activity_id")}
        if len(activities) == 1:
            decision = decide(snapshot, activities.pop())
            if decision:
                result["exercise_continuation"] = decision
    from t2ag_next.domains.course.episode_evidence import rules11
    if snapshot is not None and rules11() and any(step["action"] in ASSESSMENT_RECEIPTS for step in committed_steps):
        from .assessment_receipts import add_assessments
        add_assessments(snapshot, committed_steps, result)
    navigation = after_commit(request, result)
    if navigation is not None:
        result['navigation'] = navigation
    if any(step["action"].startswith("retest.") for step in committed_steps):
        retained = next((row for row in result.get('effects', []) if row['kind'] == 'retest_plan'
                         and row['data'].get('execution')), None)
        if retained and len([row for row in effects if row["kind"] == "retest_plan"]) == 1:
            execution = retained['data']['execution']
            result['retest_execution'] = {'plan_id': retained['id'], 'status': 'invalidated' if retained['data'].get('status') == 'invalidated' else execution['status'],
                'open_exception_ids': [row['id'] for row in execution.get('exceptions', []) if row.get('status') == 'open'],
                'next_position': (execution.get('ended') or {}).get('next_position'),
                'formal_plan_status': retained['data'].get('status')}
            for summary in result.get("assessment_receipts", []):
                if summary.get("plan_id") == retained["id"]:
                    result["retest_execution"].update({k: summary[k] for k in
                        ("remaining_assessment_slots", "slots_without_result", "credit_counts")})
                    break
    from .course_methods import public_receipt
    return public_receipt(result)


def error_response(error, *, request=None, write_status=None):
    """Add operating guidance while preserving DomainError's four-key contract."""
    from .error_dispositions import error_navigation
    request = request if isinstance(request, dict) else {}
    uncertain = error.code in {'COMMIT_UNKNOWN', 'STORAGE_IO_ERROR'}
    status = write_status or ('unknown' if uncertain else 'rejected')
    identity = request.get('request_id') or ((error.details or {}).get('request_id') if isinstance(error.details, dict) else None)
    result = {**error.as_dict(), 'persistence': status}
    try:
        result.update(error_navigation(error.code, action=request.get('action'), request_id=identity, write_status=status))
    except (DomainError, OSError, ValueError, TypeError, KeyError) as asset_error:
        # A damaged guidance asset must not replace the original commit outcome.
        result['guidance_error'] = {'code': getattr(asset_error, 'code', 'ERROR_GUIDANCE_UNAVAILABLE'),
                                    'message': str(asset_error)}
        result['next_action'] = ('Look up the original request before another write.' if uncertain
                                 else 'Retain this error and repair the installed guidance resources.')
    from t2ag_next.core.instance_layout import ACTION_STREAMS, request_stream
    if request.get('action') in ACTION_STREAMS or request.get('action') == '__journal_batch__':
        try:
            stream = request_stream(request)
        except DomainError:
            stream = None
        if stream:
            result['stream'] = stream
            if 'disposition' in result:
                result['disposition']['stream'] = stream
            if uncertain and identity:
                result['recovery'] = {'command': ['lookup', identity, '--stream', stream],
                                      'retry': 'Only the identical original request after resolving its receipt.'}
    return result


def prepare_close(instance, activity_id, *, skip=(), preferences=None):
    """Read one snapshot; never propose, display, authorize or close anything."""
    from t2ag_next.service import Journal
    from t2ag_next.service.close_preparation import prepare_close as prepare_from_snapshot
    journal = Journal(instance)
    state = journal.read_state()
    draft = prepare_from_snapshot(state, activity_id, skip=skip, preferences=preferences)
    dialogue = {"status": "disabled", "segments": []}
    course_id = draft["material"]["course_id"]
    if course_id and "material" in draft.get("r5i", {}):
        from t2ag_next.service.dialogue import read_dialogue
        dialogue = read_dialogue(instance, course_id, activity_id, state=state,
                                 instance_id=journal.last_verification.get("instance_id"))
    # Practice 2 can revisit formal facts even when practice 1 supplied no speech.
    # Only examine this authorized snapshot, outside the proposal basis.
    reconsider = draft.get("r5i", {}).get("reconsider")
    if reconsider is not None:
        from t2ag_next.service.r5i_cross import reading_index
        reconsider["cross"] = reading_index(draft["material"], dialogue)
    return {
        "ok": True,
        "read_only": True,
        **draft,
        "dialogue": dialogue,
        "host_usage_hint": "After session.close, optionally run `host-usage --host all` to preview (or `--apply` to import) passive host token usage.",
    }
