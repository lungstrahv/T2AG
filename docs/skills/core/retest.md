---
{"name":"retest","id":"builtin/retest","protection":"core","protection_reason":{"zh":"保护错题证据、学生的抽查设置、自解变式与只按实际结果变化的错题状态。","en":"Protect mistake evidence, the learner's check setting, self-solved variants and mistake states that change only by actual results."},"title":{"zh":"错题复测","en":"Mistake retests"},"entry":"entry.teach","lane":"teach","workflow":true,"steps":[{"id":"policy","actions":["retest.policy.set"],"commands":[],"clauses":["CL-RETEST-01"],"gates":["g-retest-entry"]},{"id":"record","actions":["mistake.record","mistake.recur"],"commands":[],"clauses":["CL-RETEST-02"],"gates":[]},{"id":"plan","actions":["retest.plan","retest.skip","retest.pause","retest.resume"],"commands":[],"clauses":["CL-RETEST-01","CL-GUIDE-11"],"gates":["g-retest-entry"]},{"id":"variant","actions":["variant.create","variant.admit"],"commands":[],"clauses":["CL-RETEST-02"],"gates":["g-retest-credit"]},{"id":"retest","actions":["attempt.submit","criterion.create","review.record","mistake.retest","retest.result"],"commands":[],"clauses":["CL-RETEST-02"],"gates":["g-retest-credit"]},{"id":"aged","actions":["aged_review.window","aged_review.create","aged_review.authorize"],"commands":[],"clauses":["CL-RETEST-02"],"gates":[]}],"on_failure":[{"when":"variant_unsafe","return_to":"variant"},{"when":"learner_skips","return_to":"stop"}]}
---

# Mistake retests

## zh

### start

课程有未清错题，开课抽查到期，或学生要求复测。

### done

每次复测的变式、原答、判定和计数都可追溯；错题状态按实际结果变化。

### stop

本次抽查做完、拆开或暂停即停；不把复测变成新一轮讲授。

### checks

只核本次复测涉及的错题、变式与批改。

### step/policy

开课抽查是学生个人设置（每次开课／到期才提醒）；没选过且有 Mastery 课时问一次。

### step/record

只把有效错误记成错题，写明块或题、原答与知识点根因；同一根因复发记在原错题上。

### step/plan

先看同课有效评阅、实际帮助和后来的应用。教师可用 `retest.decide` 记录取舍。已经充分掌握的项目保留依据，避免为补次数出题。仅复测时沿用本课实际习题活动，不必先备下一讲。暂停整堂课时停在原处。只推迟复测时保留未做项。

有明确约定的 every_class 按实际课次处理抽查；技术session切换先绑定原课次并复用计划。pending计划不放行，须实际完成、暂停或明确跳过；算法无可用题时不造题。

使用 `retest.execution.start`、`retest.execution.record` 和 `retest.execution.end` 留存实际开场、原答及结束。全题已答评即可结束。保留计次异常，查实后通过 `retest.execution.exception.resolve` 记录处置。


### step/variant

正式复测在展示前用 `variant.create(formal_retest=true)` 筛掉连续同 `probe` 和复用题面；当课程存在未结案 `retest_plan` 且同 `mistake_id` 槽位仍未出结果时，未显式声明 `practice_only=true` 的 `variant.create` 也会在创建前拦截重复 `probe` 或复用题面（`RETEST_REPETITION`）。`problem_id` 必须为非空字符串（`INVALID_PROBLEM_ID`）。变式须自解且判据清楚；非复测普通练习需显式传 `practice_only=true` 或另按用途准备。

### step/retest

开课抽查与日常组复测同样适用。新错题变式在展示前冻结原错因、考查步骤与独立达标条件。首次正式评阅前，补充和修改延续首答，追问不结束首答。保留每段原话及帮助先后，学生明确另起或结束时依其决定。整题按原判据评分，错题按目标步骤判断独立性，另记新缺口。用 `read assessment-context FILE` 查本题原件并拟稿，核对实际评阅回执后再办登记。参见程序目录内的 `docs/gates-and-flows.md` 中的目标证据说明。

日常组先定目标。可直接从已确认的旧检查点出回顾题。逐题用 `retest.problem.prepare` 核准题面、原判据、版本和分值，实际展示后用 `retest.problem.present` 登记。只滚动准备下一题，先回应当前交答。一条混交用 `attempt.receive` 留一次原件，各片段沿展示时的判据提交。旧题可迟交、补充、另解和订正。答后帮助与教师改判保留原答，已占题位不重复计次。考试和已冻结的整组保留原约定。

在课内 `lesson_probes` 载体上冻结唯一 `criterion` 时，须先为当前活跃抽查计划内所有未跳过、未完成错题槽位备齐变式探针并一并纳入 `criterion.create` 的 `problem_ids`（缺位将被 `RETEST_SLOTS_INCOMPLETE` 拦截，确需拆批或跳过才显式传 `allow_partial_retest_slots=true`）。

提交原答时保留实际 session_id/submitted_at，核回执的归属缺项提示；批改后登记 mistake.retest/retest.result，仍保留最终防御。作答完成、原计划剩余、正式计次、未决异常分别说明，不改标签凑次数或暗加题。

rules5 的合法随堂证据无需补造旧计划。先保留真实答评；仅在同课、时序、帮助窗口、变式与当前周期条件齐全时通过 mistake.retest 的 in_class 路径计次。已结算原答更正只改变当前资格；同一原答不会再计。


### step/aged

隔期错题按窗口出复习单，学生授权后才用。

### failure/0

变式没自解或判据不清：重做变式，不拿未验证的题考学生。

### failure/1

学生明确今天跳过：记原话，开始新块。

## en

### start

The course has open mistakes, a class-start check is due, or the learner asks for a retest.

### done

Each retest's variant, answer, judgment and count are traceable; mistake states change only by actual results.

### stop

Stop when this check is done, split or paused; a retest does not become a new lesson.

### checks

Check only this retest's mistakes, variants and reviews.

### step/policy

The class-start check is the learner's own setting (every class / when due); ask once when unset and a Mastery course exists.

<!-- t2ag-pointers -->
<a id="step-policy"></a>
[CL-RETEST-01](../../gates-and-flows.md#cl-retest-01) · [g-retest-entry](../../gates-and-flows.md#g-retest-entry)

### step/record

Record only eligible errors as mistakes, naming the block or problem, the original answer and the knowledge-point root cause; a recurrence goes on the original mistake.

<!-- t2ag-pointers -->
<a id="step-record"></a>
[CL-RETEST-02](../../gates-and-flows.md#cl-retest-02)

### step/plan

Check effective reviews, actual help and later applications. Use `retest.decide` to retain the teacher's decision when it changes follow-up. Sufficient evidence can end targeted practice without inventing credit. Use an actual exercise activity for a standalone group. Keep postponed goals open. A whole-class pause ends the turn.

With every_class, handle the check for the actual class. Bind technical continuations and reuse its plan. A pending plan does not open the gate; complete or actually pause/skip it. Do not invent questions when none are eligible.

Use `retest.execution.start`, `retest.execution.record`, and `retest.execution.end` to retain the opening, actual answers, and close of the check. The check can end once all questions are answered and assessed. Keep open credit exceptions and use `retest.execution.exception.resolve` when the outcome is established.

<!-- t2ag-pointers -->
<a id="step-plan"></a>
[CL-RETEST-01](../../gates-and-flows.md#cl-retest-01) · [CL-GUIDE-11](../../gates-and-flows.md#cl-guide-11) · [g-retest-entry](../../gates-and-flows.md#g-retest-entry)

### step/variant

Before display, use `variant.create` with `formal_retest=true` to reject the previous `probe` and reused surfaces; when a course has a pending `retest_plan` with an unsettled slot for the same `mistake_id`, `variant.create` also rejects a repeated `probe` or surface upfront (`RETEST_REPETITION`) unless `practice_only=true` is explicitly set. `problem_id` must be a nonempty string (`INVALID_PROBLEM_ID`). Fully solve the variant and freeze a clear judgment basis; non-retest practice must explicitly mark `practice_only=true` or use ordinary practice problems.

<!-- t2ag-pointers -->
<a id="step-variant"></a>
[CL-RETEST-02](../../gates-and-flows.md#cl-retest-02) · [g-retest-credit](../../gates-and-flows.md#g-retest-credit)

### step/retest

For a new mistake variant in either plan, freeze the target step and independent success condition before display. Until formal review, follow-up prompts do not end the attempt. Retain each message and the timing of help. Honor an explicit restart or stop. Score the whole problem and evaluate the target separately. Use `read assessment-context FILE` to recover and draft, then check the real review receipt before registration. See the target evidence section of `docs/gates-and-flows.md` in the runtime.

Fix group goals first. A confirmed prior checkpoint can support a review question. Approve one daily problem at a time with `retest.problem.prepare` and record actual display with `retest.problem.present`. Prepare at most the next item. Respond to the current answer first. Use `attempt.receive` once for a mixed original, then submit each fragment under the rubric shown for that problem. Keep late work, supplements, alternatives and corrections. Preserve the original after help or regrading, without occupying a second slot. Keep exams and previously frozen groups intact.

Before freezing a `lesson_probes` exercise `criterion` with `criterion.create`, ensure every unsettled, non-skipped mistake slot in the active `retest_plan` has its variant probe included in `problem_ids` (`RETEST_SLOTS_INCOMPLETE` rejects premature freezing unless `allow_partial_retest_slots=true` is explicitly set).

Retain the actual session_id/submitted_at with the answer and inspect attribution warnings. Review then record mistake.retest/retest.result; final defenses remain. Report completed work, remaining slots, formal counts and open exceptions separately; never relabel evidence or silently add a question.

Rules5 can retain actual in-class answers without reconstructing an earlier plan. Request in-class credit only when course, timing, assistance, variant and cycle evidence are established. Later corrections preserve the recorded settlement and update current eligibility.

<!-- t2ag-pointers -->
<a id="step-retest"></a>
[CL-RETEST-02](../../gates-and-flows.md#cl-retest-02) · [g-retest-credit](../../gates-and-flows.md#g-retest-credit)

### step/aged

Aged mistakes get a review sheet from their window, used only after the learner authorizes it.

<!-- t2ag-pointers -->
<a id="step-aged"></a>
[CL-RETEST-02](../../gates-and-flows.md#cl-retest-02)

### failure/0

Variant not self-solved or judgment unclear: rebuild it; never test with an unverified question.

### failure/1

The learner skips today: record their words and start the new block.
