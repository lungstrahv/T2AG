"""Explicit, reversible organization of a local instance's machine files.

The logical root retains its existing writer lock. Directory moves on Windows
cannot retain an open child lock, so maintenance moves only the closed storage
entries under that same lock and publishes the layout marker last.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import uuid

from t2ag_next.core.model import DomainError, parse_json, require

MARKER = {"schema": "t2ag.instance-layout.v1", "storage": "_store"}
# Both older flat readers and organized readers reject this marker before
# opening *any* stream. A rules bump on transactions alone cannot do that.
PERSONAL_MARKER = {"schema": "t2ag.instance-layout.v2", "storage": "_store"}
PERSONAL_FLAT = {**PERSONAL_MARKER, "storage": "."}
STORAGE_ENTRIES = ("blobs", "state.json", "migration.json", "transactions.jsonl", "governance.jsonl",
                   "governance.state.json", "telemetry.jsonl", "streams.json", "split-manifest.json",
                   "legacy-transactions.jsonl", "personal")


@dataclass(frozen=True)
class InstanceLayout:
    root: Path
    storage_path: Path
    organized: bool
    personal: bool = False
    rules10: bool = False


def _rules10_marker(organized, personal):
    # A rules9 process re-resolves this shared marker under the writer lock,
    # including on the telemetry path which does not replay either journal.
    return {"schema": "t2ag.instance-layout.v3", "storage": "_store" if organized else ".",
            "personal": "enabled" if personal else "unused"}


def _plain(path):
    for item in (path, *path.parents):
        if os.path.lexists(item):
            attributes = getattr(item.lstat(), "st_file_attributes", 0)
            require(not item.is_symlink() and not attributes & 0x400,
                    "INSTANCE_LAYOUT_PATH", "Instance layout paths cannot traverse links or reparse points.")
    return path


def resolve(instance):
    """Keep unmarked instances flat; reject ambiguous or invalid layouts."""
    root = _plain(Path(instance).absolute())
    if root.name.casefold() == "_store" and os.path.lexists(root.parent / "instance.json"):
        parent = resolve(root.parent)
        require(not parent.organized or parent.storage_path != root,
                "INSTANCE_LAYOUT_ROOT", f"Use the logical instance root, not its internal storage: {root.parent}")
    marker = _plain(root / "instance.json")
    storage = _plain(root / "_store")
    if not marker.exists():
        require(not storage.exists() and not os.path.lexists(root / "personal"), "INSTANCE_LAYOUT_AMBIGUOUS",
                "Unmarked _store exists; inspect and restore the interrupted organization before use.")
        return InstanceLayout(root, root, False)
    require(marker.is_file(), "INSTANCE_LAYOUT_INVALID", "instance.json must be a layout marker file.")
    try:
        value = parse_json(marker.read_bytes())
    except DomainError as exc:
        raise DomainError("INSTANCE_LAYOUT_INVALID", "Invalid instance layout marker.") from exc
    require(isinstance(value, dict), "INSTANCE_LAYOUT_INVALID", "Unsupported instance layout marker.")
    organized = value.get("storage") == "_store"
    personal = value in (PERSONAL_MARKER, PERSONAL_FLAT) or value.get("personal") == "enabled"
    rules10 = value == _rules10_marker(organized, personal)
    require(rules10 or value in (MARKER, PERSONAL_MARKER, PERSONAL_FLAT),
            "INSTANCE_LAYOUT_INVALID", "Unsupported instance layout marker.")
    if not organized:
        require(not storage.exists(), "INSTANCE_LAYOUT_AMBIGUOUS", "Flat storage has an unexpected _store.")
        require(personal or not os.path.lexists(root / "personal"),
                "INSTANCE_LAYOUT_INVALID", "Personal storage requires its current layout marker.")
        return InstanceLayout(root, root, False, personal, rules10)
    require(storage.is_dir(), "INSTANCE_LAYOUT_INVALID", "Organized storage directory is missing.")
    require(personal or not os.path.lexists(storage / "personal"),
            "INSTANCE_LAYOUT_INVALID", "Personal storage requires its current layout marker.")
    require(not any((root / name).exists() for name in STORAGE_ENTRIES),
            "INSTANCE_LAYOUT_AMBIGUOUS", "Machine storage exists both at the root and under _store.")
    return InstanceLayout(root, storage, True, personal, rules10)


def protect_personal_layout(store):
    """Called under the existing instance lock before first private publication."""
    from t2ag_next import action_registry
    if store.layout.rules10 or action_registry.CURRENT >= 10:
        protect_rules10_layout(store, personal=True)
        return
    if store.layout.personal:
        return
    _publish_marker(store, PERSONAL_MARKER if store.layout.organized else PERSONAL_FLAT)


def protect_rules10_layout(store, *, personal=False):
    """Fence all old writers under the same lock before a rules10 append."""
    layout = store.layout
    if layout.rules10 and (layout.personal or not personal):
        return
    _publish_marker(store, _rules10_marker(layout.organized, layout.personal or personal))


def _publish_marker(store, marker):
    temporary = store.root / (".instance-layout-" + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write((json.dumps(marker, sort_keys=True) + "\n").encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, store.root / "instance.json")
        store._directory_sync(store.root)
    finally:
        temporary.unlink(missing_ok=True)
    store._resolve_layout()


def _rename(source, destination):
    # Never replace a conflicting path, even during recovery.
    require(not os.path.lexists(destination), "INSTANCE_LAYOUT_CONFLICT", "A relocation destination already exists.")
    source.rename(destination)


def organize(instance):
    """Move closed machine entries under _store without copying assets.

    This is offline maintenance for cooperating Journal users. Existing journal
    bytes, asset identities and the logical root's lock are retained. Failures
    restore moved entries in reverse order; unresolved recovery paths are kept.
    """
    from t2ag_next.core.journal import Journal

    layout = resolve(instance)
    require(layout.root.is_dir(), "NOT_INITIALIZED", "Organize an existing instance.")
    store = Journal(layout.root)
    require(store.log_path.is_file(), "NOT_INITIALIZED", "Organize an initialized instance.")
    with store._lock():
        state, entries, _, _ = store._read_locked()
        layout = resolve(store.root)
        result = {"ok": True, "root": str(layout.root), "storage_path": str(layout.root / "_store"),
                  "organized": True, "changed": not layout.organized,
                  "instance_id": entries[0]["instance_id"], "revision": state["revision"]}
        if layout.organized:
            return result
        storage = layout.root / "_store"
        temporary = layout.root / (".instance-layout-" + uuid.uuid4().hex + ".tmp")
        moved = []
        created = False
        published = False
        try:
            storage.mkdir()
            created = True
            for name in STORAGE_ENTRIES:
                source = _plain(layout.root / name)
                if source.exists():
                    _rename(source, storage / name)
                    moved.append(name)
            with temporary.open("xb") as stream:
                marker = (_rules10_marker(True, layout.personal) if layout.rules10 else
                          PERSONAL_MARKER if layout.personal else MARKER)
                stream.write((json.dumps(marker, sort_keys=True) + "\n").encode("utf-8"))
                stream.flush()
                os.fsync(stream.fileno())
            store._directory_sync(storage)
            store._directory_sync(layout.root)
            if layout.personal or layout.rules10:
                os.replace(temporary, layout.root / "instance.json")
            else:
                _rename(temporary, layout.root / "instance.json")
            published = True
            store._directory_sync(layout.root)
        except (OSError, DomainError) as exc:
            unresolved = []
            if published:
                # The marker already names the fully moved storage. A failed
                # final directory flush does not justify undoing publication.
                raise DomainError("INSTANCE_LAYOUT_DURABILITY_UNKNOWN",
                                  "Layout was published but directory persistence was not confirmed.", result) from exc
            for name in reversed(moved):
                try:
                    _rename(storage / name, layout.root / name)
                except (OSError, DomainError):
                    unresolved.append(str(storage / name))
            try:
                if temporary.exists():
                    temporary.unlink()
                if created:
                    storage.rmdir()
            except OSError:
                unresolved.append(str(storage))
            if not created and storage.exists():
                unresolved.append(str(storage))
            if not (layout.personal or layout.rules10) and (layout.root / "instance.json").exists():
                unresolved.append(str(layout.root / "instance.json"))
            raise DomainError("INSTANCE_LAYOUT_MOVE_FAILED", "Instance organization failed; preserved recovery paths require inspection." if unresolved else
                              "Instance organization failed; the original layout was restored.",
                              {"restored": not unresolved, "recovery_paths": unresolved}) from exc
        return result


# Frozen A0 rules6 routing; unknown names never acquire a default write route.
MAIN_STREAM = "_store/transactions.jsonl"
SIDE_STREAMS = {'governance': '_store/governance.jsonl', 'telemetry': '_store/telemetry.jsonl', 'exchange': None}

ACTION_STREAMS = {'__builtin_teacher_defaults__': 'transactions',
 'activity.close.confirm': 'transactions',
 'activity.close.propose': 'transactions',
 'activity.close.withdraw': 'transactions',
 'activity.create': 'transactions',
 'activity.reopen': 'transactions',
 'activity.route': 'transactions',
 'activity.save': 'transactions',
 'activity.start': 'transactions',
 'after_class.append': 'transactions',
 'aged_review.authorize': 'transactions',
 'aged_review.create': 'transactions',
 'aged_review.window': 'transactions',
 'attempt.help.declare': 'transactions',
 'attempt.receive': 'transactions',
 'attempt.submit': 'transactions',
 'binding.create': 'transactions',
 'binding.record': 'transactions',
 'binding.retire': 'transactions',
 'binding.transition': 'transactions',
 'block.confirm': 'transactions',
 'block.create': 'transactions',
 'block.defer': 'transactions',
 'block.present': 'transactions',
 'block.supplement.record': 'transactions',
 'bridge.configure': 'transactions',
 'bridge.import': 'transactions',
 'bridge.pause': 'transactions',
 'bridge.receipt.ack': 'transactions',
 'bridge.receipt.prepare': 'transactions',
 'bridge.reject': 'transactions',
 'checkpoint.record': 'transactions',
 'classroom.handoff': 'transactions',
 'classroom.intent': 'transactions',
 'classroom.preferences': 'transactions',
 'close_review.preferences.set': 'transactions',
 'cloud.anchor.resolve': 'transactions',
 'cloud.baseline.create': 'transactions',
 'cloud.compatibility.configure': 'transactions',
 'cloud.directive.create': 'transactions',
 'cloud.directive.transition': 'transactions',
 'cloud.event.apply': 'transactions',
 'cloud.event.import': 'transactions',
 'cloud.handoff.decide': 'transactions',
 'cloud.handoff.import': 'transactions',
 'cloud.receipt.finalize': 'transactions',
 'cloud.receipt.prepare': 'transactions',
 'completion.record': 'transactions',
 'comprehension.assess': 'transactions',
 'comprehension.attribute_retrospective': 'transactions',
 'comprehension.correct': 'transactions',
 'comprehension.record': 'transactions',
 'comprehension.recover': 'transactions',
 'comprehension.submit': 'transactions',
 'continuity.remap': 'transactions',
 'course.activate': 'transactions',
 'course.close.confirm': 'transactions',
 'course.close.propose': 'transactions',
 'course.close.withdraw': 'transactions',
 'course.create': 'transactions',
 'course.definition.revise': 'transactions',
 'course.pause': 'transactions',
 'course.resume': 'transactions',
 'course.retake.start': 'transactions',
 'course.teacher': 'transactions',
 'course_method.revise': 'transactions',
 'course_method.save': 'transactions',
 'course_method.withdraw': 'transactions',
 'coverage.decide': 'transactions',
 'criterion.create': 'transactions',
 'dialogue.bind': 'transactions',
 'engagement.courses.set': 'transactions',
 'engagement.create': 'transactions',
 'engagement.entry.record': 'transactions',
 'engagement.record': 'transactions',
 'engagement.transition': 'transactions',
 'exam.create': 'transactions',
 'exam.flag.confirm': 'transactions',
 'exam.grade': 'transactions',
 'exam.process.record': 'transactions',
 'exam.recover_mistakes': 'transactions',
 'exam.reinforcement.configure': 'transactions',
 'exam.reinforcement.correct': 'transactions',
 'exam.reinforcement.record': 'transactions',
 'exam.reminder': 'transactions',
 'exam.review.complete': 'transactions',
 'exam.select': 'transactions',
 'exam.self_assess': 'transactions',
 'exam.settle': 'transactions',
 'exam.submit': 'transactions',
 'exam_bank.expose': 'transactions',
 'exam_bank.freeze': 'transactions',
 'exam_bank.import': 'transactions',
 'exam_bank.register': 'transactions',
 'exercise.closure.set': 'transactions',
 'exercise.configure': 'transactions',
 'exercise.reorder': 'transactions',
 'exercise.source_order.confirm': 'transactions',
 'experience.term': 'transactions',
 'external.consume': 'transactions',
 'external.rebind': 'transactions',
 'external.register': 'transactions',
 'external.relocate': 'transactions',
 'feeling.record': 'transactions',
 'gov.history.record': 'governance',
 'gov.issue.open': 'governance',
 'gov.issue.recur': 'governance',
 'gov.issue.resolve': 'governance',
 'gov.maintenance.complete': 'governance',
 'gov.rule.migrate': 'governance',
 'gov.rule.register': 'governance',
 'gov.rule.update': 'governance',
 'gov.rule.use': 'governance',
 'group.activate': 'transactions',
 'group.assess': 'transactions',
 'group.close': 'transactions',
 'group.closure.configure': 'transactions',
 'group.condition.record': 'transactions',
 'group.frequency.configure': 'transactions',
 'group.keystone.complete': 'transactions',
 'group.keystone.enter': 'transactions',
 'group.keystones.configure': 'transactions',
 'group.observation.record': 'transactions',
 'group.plan.revise': 'transactions',
 'group.propose': 'transactions',
 'group.review': 'transactions',
 'group.schedule.configure': 'transactions',
 'group.scope.change': 'transactions',
 'group.thresholds.configure': 'transactions',
 'group.time_plan.configure': 'transactions',
 'group.triage': 'transactions',
 'handoff.create': 'transactions',
 'handoff.resolve': 'transactions',
 'hint.authorize': 'transactions',
 'hint.record': 'transactions',
 'history.redirect.register': 'transactions',
 'illustration.record': 'transactions',
 'inquiry.append': 'transactions',
 'journal.record': 'transactions',
 'keystone.confirm': 'transactions',
 'keystone.record': 'transactions',
 'keystone.review': 'transactions',
 'knowledge.link': 'transactions',
 'knowledge.tag': 'transactions',
 'knowledge.unlink': 'transactions',
 'knowledge.untag': 'transactions',
 'knowledge.withdraw': 'transactions',
 'learning_segment.complete': 'transactions',
 'learning_structure.configure': 'transactions',
 'lesson.prepare_next': 'transactions',
 'lessonmap.create': 'transactions',
 'maintenance.rebind_assets': 'transactions',
 'method.consume': 'transactions',
 'method.feedback.record': 'transactions',
 'method_use.apply': 'transactions',
 'method_use.record': 'transactions',
 'migration.cursor.map': 'transactions',
 'migration.cursor.recover': 'transactions',
 'migration.cursor.restate': 'transactions',
 'migration.cursor.resume_comprehension': 'transactions',
 'migration.exercise.recover': 'transactions',
 'migration.mistake.recover': 'transactions',
 'migration.question.recover': 'transactions',
 'migration.reconcile': 'transactions',
 'migration.recover_issues': 'governance',
 'milestone.record': 'transactions',
 'mistake.record': 'transactions',
 'mistake.recur': 'transactions',
 'mistake.retest': 'transactions',
 'mood.record': 'transactions',
 'ocr.capture': 'transactions',
 'ocr.correct': 'transactions',
 'ocr.verify': 'transactions',
 'page.from_ocr': 'transactions',
 'page.register': 'transactions',
 'pattern.method.configure': 'transactions',
 'pattern.observe': 'transactions',
 'pattern.record': 'transactions',
 'pattern.review': 'transactions',
 'personal.change': 'transactions',
 'planning.conditions.record': 'transactions',
 'planning.confirm': 'transactions',
 'planning.present': 'transactions',
 'planning.propose': 'transactions',
 'planning.reject': 'transactions',
 'planning.revise': 'transactions',
 'praxis.feedback.record': 'transactions',
 'praxis.record': 'transactions',
 'preparation.create': 'transactions',
 'problem.add': 'transactions',
 'project.verification.plan': 'transactions',
 'project.verification.scope': 'transactions',
 'project.verification.start': 'transactions',
 'question.answer': 'transactions',
 'question.close': 'transactions',
 'question.merge': 'transactions',
 'question.open': 'transactions',
 'question.problem.backfill': 'transactions',
 'question.reopen': 'transactions',
 'reading.context.confirm': 'transactions',
 'reading.contribution.import': 'transactions',
 'reading.create': 'transactions',
 'reading.note.record': 'transactions',
 'reading.preferences.set': 'transactions',
 'reading.progress.record': 'transactions',
 'reading.receipt.ack': 'transactions',
 'reading.receipt.prepare': 'transactions',
 'reading.resources.append': 'transactions',
 'reading.transition': 'transactions',
 'reflection.record': 'transactions',
 'reflection.research': 'transactions',
 'reflection.review': 'transactions',
 'registry.alias': 'transactions',
 'registry.retire': 'transactions',
 'retest.decide': 'transactions',
 'retest.execution.end': 'transactions',
 'retest.execution.exception.resolve': 'transactions',
 'retest.execution.record': 'transactions',
 'retest.execution.start': 'transactions',
 'retest.invalidate_duplicate': 'transactions',
 'retest.pause': 'transactions',
 'retest.plan': 'transactions',
 'retest.plan.cancel': 'transactions',
 'retest.policy.set': 'transactions',
 'retest.problem.prepare': 'transactions',
 'retest.problem.present': 'transactions',
 'retest.result': 'transactions',
 'retest.resume': 'transactions',
 'retest.skip': 'transactions',
 'review.record': 'transactions',
 'scan.record': 'transactions',
 'scope.create': 'transactions',
 'session.class.bind': 'transactions',
 'session.close': 'transactions',
 'session.learning_day.record': 'transactions',
 'session.opening': 'transactions',
 'session.start': 'transactions',
 'skin.register': 'transactions',
 'skin.select': 'transactions',
 'source.register': 'transactions',
 'student.update': 'transactions',
 'suggestion.decide': 'transactions',
 'suggestion.propose': 'transactions',
 'teacher.overlay.revise': 'transactions',
 'teacher.register': 'transactions',
 'teacher.template.revise': 'transactions',
 'telemetry.record': 'telemetry',
 'thought.record': 'transactions',
 'ticket.issue': 'transactions',
 'time.record': 'transactions',
 'variant.admit': 'transactions',
 'variant.create': 'transactions',
 'vocabulary.anki.record': 'transactions',
 'vocabulary.import_legacy': 'transactions',
 'vocabulary.inbox.import': 'transactions',
 'vocabulary.root.decide': 'transactions',
 'vocabulary.root.graduate': 'transactions',
 'vocabulary.word.settle': 'transactions'}

INTERNAL_STREAM_MODES = {'__journal_initialize__': 'explicit_journal_stream',
 'migration.install.verified': 'offline_import_only',
 '__journal_batch__': 'children_same_stream'}

KIND_STREAMS = {'activity': 'transactions',
 'adr': 'governance',
 'aged_calendar': 'transactions',
 'aged_review': 'transactions',
 'aged_window': 'transactions',
 'alias': 'transactions',
 'asset_verification': 'transactions',
 'attempt': 'transactions',
 'binding': 'transactions',
 'block': 'transactions',
 'bridge': 'transactions',
 'campaign': 'governance',
 'case_matrix': 'governance',
 'checkpoint': 'transactions',
 'classroom_handoff': 'transactions',
 'classroom_intent': 'transactions',
 'classroom_preferences': 'transactions',
 'close': 'transactions',
 'cloud_baseline': 'transactions',
 'cloud_candidate': 'transactions',
 'cloud_directive': 'transactions',
 'cloud_event': 'transactions',
 'cloud_handoff': 'transactions',
 'cloud_sync_attempt': 'transactions',
 'cloud_sync_receipt': 'transactions',
 'completion': 'transactions',
 'continuity_map': 'transactions',
 'contribution': 'transactions',
 'course': 'transactions',
 'course_close': 'transactions',
 'course_method': 'transactions',
 'course_method_use': 'transactions',
 'criterion': 'transactions',
 'cursor': 'transactions',
 'dialogue': 'transactions',
 'engagement': 'transactions',
 'engagement_entry': 'transactions',
 'evidence_attribution': 'transactions',
 'evolution': 'governance',
 'exam': 'transactions',
 'exam_bank': 'transactions',
 'exam_reinforcement': 'transactions',
 'exam_selection': 'transactions',
 'exercise': 'transactions',
 'experience_term': 'transactions',
 'external': 'transactions',
 'external_revision': 'transactions',
 'external_use': 'transactions',
 'governance_history': 'governance',
 'governance_run': 'governance',
 'governance_verdict': 'governance',
 'group': 'transactions',
 'group_assessment': 'transactions',
 'group_condition_evidence': 'transactions',
 'group_keystone_entry': 'transactions',
 'group_observation': 'transactions',
 'group_progress': 'transactions',
 'group_review': 'transactions',
 'group_triage': 'transactions',
 'handoff': 'transactions',
 'history': 'category: journal=>transactions; otherwise=>governance',
 'history_redirect': 'transactions',
 'illustration': 'transactions',
 'independent_review': 'governance',
 'issue': 'governance',
 'keystone': 'transactions',
 'knowledge_note': 'transactions',
 'learning_plan': 'transactions',
 'learning_plan_revision': 'transactions',
 'learning_segment': 'transactions',
 'learning_structure': 'transactions',
 'legacy_file': 'transactions',
 'lessonmap': 'transactions',
 'method_feedback': 'transactions',
 'method_use': 'transactions',
 'migration': 'transactions',
 'migration_recovery': 'interpretation: legacy_issue_sections_v1=>governance; otherwise=>transactions',
 'milestone': 'transactions',
 'mistake': 'transactions',
 'ocr_correction': 'transactions',
 'ocr_raw': 'transactions',
 'ocr_verification': 'transactions',
 'page': 'transactions',
 'page_head': 'transactions',
 'pattern': 'transactions',
 'personal': 'transactions',
 'planning_conditions': 'transactions',
 'planning_conditions_revision': 'transactions',
 'praxis': 'transactions',
 'preparation': 'transactions',
 'question': 'transactions',
 'reading': 'transactions',
 'reading_context': 'transactions',
 'reading_contribution': 'transactions',
 'reading_event': 'transactions',
 'reading_note': 'transactions',
 'reading_receipt': 'transactions',
 'receipt': 'transactions',
 'reconciliation': 'transactions',
 'reflection': 'transactions',
 'retest_plan': 'transactions',
 'review': 'transactions',
 'rule': 'governance',
 'scan': 'transactions',
 'scope': 'transactions',
 'session': 'transactions',
 'skin': 'transactions',
 'source': 'transactions',
 'student': 'transactions',
 'study_note': 'transactions',
 'suggestion': 'transactions',
 'teacher': 'transactions',
 'teacher_overlay': 'transactions',
 'teacher_overlay_revision': 'transactions',
 'teacher_revision': 'transactions',
 'thought': 'transactions',
 'ticket': 'transactions',
 'timespan': 'transactions',
 'validation': 'governance',
 'variant': 'transactions',
 'version_qualification': 'governance',
 'version_record': 'governance',
 'vocabulary': 'transactions'}


def effect_stream(effect):
    kind, data = effect["kind"], effect["data"]
    require(kind in KIND_STREAMS, "STREAM_MISMATCH", f"Unregistered entity stream: {kind}")
    if kind == "history":
        return "transactions" if data.get("category") == "journal" else "governance"
    if kind == "migration_recovery":
        return "governance" if data.get("interpretation") == "legacy_issue_sections_v1" else "transactions"
    return KIND_STREAMS[kind]


def action_stream(action):
    require(action in ACTION_STREAMS, "STREAM_MISMATCH", f"Action has no ordinary stream: {action}")
    return ACTION_STREAMS[action]


def request_stream(request):
    if request.get("action") != "__journal_batch__":
        return action_stream(request.get("action"))
    from t2ag_next.action_registry import INTERNAL
    steps = request.get("payload", {}).get("steps")
    require(isinstance(steps, list) and bool(steps), "BATCH_INVALID", "A batch needs public steps.")
    require(all(isinstance(step, dict) and step.get("action") not in INTERNAL
                and step.get("action") not in INTERNAL_STREAM_MODES for step in steps),
            "BATCH_INVALID", "Internal actions cannot be batch steps.")
    streams = {action_stream(step.get("action")) for step in steps}
    require(len(streams) == 1 and "telemetry" not in streams, "BATCH_CROSS_STREAM",
            "Every batch step must use the same state stream.")
    return streams.pop()


def registered_stream_paths(instance, *, include_missing=False):
    layout = resolve(instance)
    marker = _plain(layout.storage_path / "streams.json")
    configured = {"transactions": MAIN_STREAM, **SIDE_STREAMS}
    if marker.exists():
        value = parse_json(marker.read_bytes())
        require(isinstance(value, dict) and set(value) == {"schema", "enabled"}
                and value["schema"] == "t2ag.streams.v1"
                and isinstance(value["enabled"], list)
                and len(value["enabled"]) == len(set(value["enabled"]))
                and "transactions" in value["enabled"]
                and all(name in configured and configured[name] is not None for name in value["enabled"]),
                "INSTANCE_LAYOUT_INVALID", "Invalid enabled stream inventory.")
        names = value["enabled"]
    else:
        names = ["transactions"]
        require(not (layout.storage_path / "split-manifest.json").exists(),
                "INSTANCE_LAYOUT_INVALID", "Split instance is missing its enabled stream inventory.")
        require(not any((layout.storage_path / Path(path).name).exists()
                        for name, path in SIDE_STREAMS.items() if path is not None),
                "INSTANCE_LAYOUT_AMBIGUOUS", "Unregistered side streams require inspection.")
    result = {name: _plain(layout.storage_path / Path(configured[name]).name) for name in names}
    if marker.exists() and not include_missing:
        require(all(path.is_file() for path in result.values()), "INSTANCE_LAYOUT_INVALID",
                "An enabled stream file is missing.")
    return result if include_missing else {name: path for name, path in result.items() if path.exists()}

# Existing frozen-import carriers; read-only classification, never new rules6 puts.
LEGACY_KIND_STREAMS = {
    "rule_contract": "governance",
    "artifact_identity": "transactions", "exam_debt": "transactions",
    "legacy_bridge": "transactions", "legacy_cloud": "transactions",
    "legacy_cloud_item": "transactions", "legacy_identity": "transactions",
    "legacy_preparation": "transactions", "legacy_view": "transactions",
    "teaching_event": "transactions", "teaching_log": "transactions",
    # Frozen mapper's variable/conditional add() arguments, observed in the
    # revision887 real snapshot; historical learning carriers, never new puts.
    "legacy_record": "transactions", "legacy_mistake": "transactions",
    "legacy_question": "transactions", "lifecycle_event": "transactions",
    "legacy_close": "transactions",
}


def historical_effect_stream(effect):
    if effect["kind"] in LEGACY_KIND_STREAMS:
        return LEGACY_KIND_STREAMS[effect["kind"]]
    return effect_stream(effect)
