"""Actions a v4 journal record may name, per checker rules version (REL-030 contract §2.4).

Pure data. `journal.py` reads `ALLOWED` and `CURRENT` on every call and depends on nothing else here;
this module never imports the service layer. `ALLOWED[CURRENT]` equals `service.actions()` plus the
internal direct writes in `INTERNAL` (pinned by tests/test_journal_v4.py). A set that has been
released is never edited in place: a changed registry is a new rules version with its own set.
"""

CURRENT = 11

# Written straight through Journal (not service.dispatch): genesis, built-in teacher defaults, asset rebind,
# migration install/issue recovery and cloud receipt prepare/finalize.
INTERNAL = frozenset({
    "personal.change",
    "__builtin_teacher_defaults__",
    "__journal_initialize__",
    "__journal_batch__",
    "cloud.receipt.finalize",
    "cloud.receipt.prepare",
    "maintenance.rebind_assets",
    "migration.install.verified",
    "migration.recover_issues",
})

ALLOWED = {
    1: frozenset({
        "__builtin_teacher_defaults__",
        "__journal_initialize__",
        "activity.close.confirm",
        "activity.close.propose",
        "activity.close.withdraw",
        "activity.create",
        "activity.reopen",
        "activity.route",
        "activity.save",
        "activity.start",
        "aged_review.authorize",
        "aged_review.create",
        "aged_review.window",
        "attempt.submit",
        "binding.create",
        "binding.record",
        "binding.retire",
        "binding.transition",
        "block.confirm",
        "block.create",
        "block.defer",
        "block.present",
        "block.supplement.record",
        "bridge.configure",
        "bridge.import",
        "bridge.pause",
        "bridge.receipt.ack",
        "bridge.receipt.prepare",
        "bridge.reject",
        "checkpoint.record",
        "close_review.preferences.set",
        "cloud.anchor.resolve",
        "cloud.baseline.create",
        "cloud.compatibility.configure",
        "cloud.directive.create",
        "cloud.directive.transition",
        "cloud.event.apply",
        "cloud.event.import",
        "cloud.handoff.decide",
        "cloud.handoff.import",
        "cloud.receipt.finalize",
        "cloud.receipt.prepare",
        "completion.record",
        "comprehension.assess",
        "comprehension.record",
        "comprehension.submit",
        "continuity.remap",
        "course.activate",
        "course.close.confirm",
        "course.close.propose",
        "course.close.withdraw",
        "course.create",
        "course.definition.revise",
        "course.pause",
        "course.resume",
        "course.retake.start",
        "course.teacher",
        "coverage.decide",
        "criterion.create",
        "engagement.courses.set",
        "engagement.create",
        "engagement.entry.record",
        "engagement.record",
        "engagement.transition",
        "exam.create",
        "exam.flag.confirm",
        "exam.grade",
        "exam.process.record",
        "exam.recover_mistakes",
        "exam.reinforcement.configure",
        "exam.reinforcement.record",
        "exam.reminder",
        "exam.review.complete",
        "exam.select",
        "exam.self_assess",
        "exam.settle",
        "exam.submit",
        "exam_bank.expose",
        "exam_bank.freeze",
        "exam_bank.import",
        "exam_bank.register",
        "exercise.closure.set",
        "exercise.configure",
        "exercise.reorder",
        "exercise.source_order.confirm",
        "external.consume",
        "external.rebind",
        "external.register",
        "external.relocate",
        "feeling.record",
        "gov.history.record",
        "gov.issue.open",
        "gov.issue.recur",
        "gov.issue.resolve",
        "gov.maintenance.complete",
        "gov.rule.migrate",
        "gov.rule.register",
        "gov.rule.update",
        "gov.rule.use",
        "group.activate",
        "group.assess",
        "group.close",
        "group.closure.configure",
        "group.condition.record",
        "group.frequency.configure",
        "group.keystone.complete",
        "group.keystone.enter",
        "group.keystones.configure",
        "group.observation.record",
        "group.plan.revise",
        "group.propose",
        "group.review",
        "group.schedule.configure",
        "group.scope.change",
        "group.thresholds.configure",
        "group.time_plan.configure",
        "group.triage",
        "handoff.create",
        "handoff.resolve",
        "hint.authorize",
        "hint.record",
        "history.redirect.register",
        "illustration.record",
        "keystone.confirm",
        "keystone.record",
        "keystone.review",
        "knowledge.link",
        "knowledge.tag",
        "knowledge.unlink",
        "knowledge.untag",
        "knowledge.withdraw",
        "learning_segment.complete",
        "learning_structure.configure",
        "lesson.prepare_next",
        "lessonmap.create",
        "maintenance.rebind_assets",
        "method.consume",
        "method.feedback.record",
        "migration.cursor.map",
        "migration.cursor.recover",
        "migration.cursor.restate",
        "migration.cursor.resume_comprehension",
        "migration.exercise.recover",
        "migration.install.verified",
        "migration.mistake.recover",
        "migration.question.recover",
        "migration.reconcile",
        "migration.recover_issues",
        "milestone.record",
        "mistake.record",
        "mistake.recur",
        "mistake.retest",
        "mood.record",
        "ocr.capture",
        "ocr.correct",
        "ocr.verify",
        "page.from_ocr",
        "page.register",
        "pattern.method.configure",
        "pattern.observe",
        "pattern.record",
        "pattern.review",
        "planning.conditions.record",
        "planning.confirm",
        "planning.present",
        "planning.propose",
        "planning.reject",
        "planning.revise",
        "praxis.record",
        "preparation.create",
        "problem.add",
        "project.verification.plan",
        "project.verification.scope",
        "project.verification.start",
        "question.answer",
        "question.close",
        "question.merge",
        "question.open",
        "question.problem.backfill",
        "question.reopen",
        "reading.context.confirm",
        "reading.contribution.import",
        "reading.create",
        "reading.note.record",
        "reading.receipt.ack",
        "reading.receipt.prepare",
        "reading.resources.append",
        "reading.transition",
        "reflection.record",
        "reflection.review",
        "registry.alias",
        "registry.retire",
        "retest.pause",
        "retest.plan",
        "retest.policy.set",
        "retest.result",
        "retest.resume",
        "retest.skip",
        "review.record",
        "scan.record",
        "scope.create",
        "session.close",
        "session.opening",
        "session.start",
        "skin.register",
        "skin.select",
        "source.register",
        "student.update",
        "suggestion.decide",
        "suggestion.propose",
        "teacher.overlay.revise",
        "teacher.register",
        "teacher.template.revise",
        "thought.record",
        "ticket.issue",
        "time.record",
        "variant.admit",
        "variant.create",
        "vocabulary.anki.record",
        "vocabulary.import_legacy",
        "vocabulary.inbox.import",
        "vocabulary.root.decide",
        "vocabulary.root.graduate",
        "vocabulary.word.settle",
    }),
}

# 2: comprehension.correct (a teacher's retained correction of the latest answer's judgment at an open gate).
ALLOWED[2] = ALLOWED[1] | {"comprehension.correct"}

# 3: explicitly retrospective recovery of a presented block's missing criterion.
ALLOWED[3] = ALLOWED[2] | {"comprehension.recover"}

# 4: retained retrospective attribution and actual-class retest corrections.
ALLOWED[4] = ALLOWED[3] | {"comprehension.attribute_retrospective", "session.class.bind", "retest.invalidate_duplicate"}

# 5: retained episode declarations and class-check execution, separate from credit.
ALLOWED[5] = ALLOWED[4] | {
    "attempt.help.declare", "retest.execution.start", "retest.execution.record",
    "retest.execution.end", "retest.execution.exception.resolve",
}

# Frozen at REL-030 W-6 (contract §2.4 N3; user 2026-10-12: sha256 of the sorted set).
# Algorithm: hashlib.sha256("\n".join(sorted(ALLOWED[v])).encode("utf-8")).hexdigest().
# A released set is never edited in place: change the registry only by adding a new rules
# version with its own set and digest (pinned by tests/test_journal_v4.py).
ALLOWED_DIGEST = {
    1: "1a6f4b17a61a2c7501bd468c9da96b3a88787494b053ba631d461ab6e14710ff",
    2: "8785c49c162f8d5688e13ab9cc95e2b3aba5762707a9555ed948b3cc4abfb401",
    3: "09a1b76964ccca813b59c191a8e4db503b8e3cdba57bbde6a928300136454c7c",
    4: "0546c6720789aae958e18a72b4a10809d5c239116352046e7dbf6793e1d0df8c",
    5: "c1fc874546c0a897b05b41624b111fa76c734a4bf302c1fec6a31f49f6a187db",
}

# 6: single-stream batches, neutral dialogues and retained learning facts.
ALLOWED[6] = ALLOWED[5] | {'inquiry.append', 'retest.plan.cancel', 'session.learning_day.record', 'praxis.feedback.record', 'journal.record', 'exam.reinforcement.correct', 'dialogue.bind', 'after_class.append', '__journal_batch__'}
ALLOWED_DIGEST[6] = '48f846e58dbaf5c73b08d1cce8d128e57dbd55ab49f35aa1ea431383543f82fc'

# 7: per-edition reading stops and preferences on the existing learning stream.
ALLOWED[7] = ALLOWED[6] | {"reading.preferences.set", "reading.progress.record"}
ALLOWED_DIGEST[7] = "dd0c7fa197c358246255f726f3964de9a63679ed596212f5d56c0db616c68ad5"

# 8: course-scoped extensions to the vocabulary and sourced revisions to a teacher's reflection.
ALLOWED[8] = ALLOWED[7] | {"experience.term", "reflection.research"}
ALLOWED_DIGEST[8] = "f68f638f3f4dd24f016d6616476d718983d9a7bcaeba67d7ad4f79721956d43b"

# 9: deletable personal decisions use their own write boundary, never a batch step.
ALLOWED[9] = ALLOWED[8] | {"personal.change"}
ALLOWED_DIGEST[9] = "2ef3062cc925547c9886deb2b58d857e5d81b2caf322ec2b0c54cfe2ed189bab"

# 10: Per-question commitments, course methods and staged lessons.
ALLOWED[10] = ALLOWED[9] | {
    'attempt.receive',
    'classroom.handoff',
    'classroom.intent',
    'classroom.preferences',
    'course_method.revise',
    'course_method.save',
    'course_method.withdraw',
    'method_use.apply',
    'method_use.record',
    'retest.decide',
    'retest.problem.prepare',
    'retest.problem.present',
}
ALLOWED_DIGEST[10] = "61badf7a202fb2c500c4454d68af108e09c1c743b1f55f4cc226e1ba37ff8b3b"

# 11: Same public actions, new frozen retest targets and credit semantics.
# Earlier checkers must not settle these records from the whole-problem grade.
ALLOWED[11] = ALLOWED[10]
ALLOWED_DIGEST[11] = "61badf7a202fb2c500c4454d68af108e09c1c743b1f55f4cc226e1ba37ff8b3b"
