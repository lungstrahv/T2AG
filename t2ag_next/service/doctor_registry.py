"""Read-only four-question semantic registry for retained doctor checks and families."""
from __future__ import annotations

from copy import deepcopy

from t2ag_next.core.model import DomainError, require


DOCTOR_CHECK_SEMANTICS: dict[str, dict] = {
    "route.invalid": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "校验每门课程的 current_activity_id 是否指向真实存在且归属该课程的活动记录。",
            "en": "Verifies that each course's current_activity_id points to an existing activity belonging to that course.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "routes",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对课程前台活动悬空引用或跨课错挂路由的诊断可见性。",
            "en": "Loses diagnostic detection of dangling foreground activity pointers or cross-course route mismatches.",
        },
    },
    "course.uncertain": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "在遗留建议模式（rules<5）及维护建议流中，标出仍携带 uncertainties 的迁移/导入课程。",
            "en": "Flags imported or legacy courses carrying unresolved uncertainties in advisory doctor mode (rules<5) and maintenance advisories.",
        },
        "tier": {
            "severity": "REVIEW",
            "family": "routes",
            "retirement_policy": "advisory_retention",
        },
        "loss_if_removed": {
            "zh": "失去对未核清遗留课程歧义的提醒，易导致后续课堂按猜测路线推进。",
            "en": "Loses visibility into unreconciled legacy course ambiguities before downstream teaching relies on them.",
        },
    },
    "cursor.orphan": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "校验每条 cursor 进度游标是否对应一条真实存在的 activity 记录。",
            "en": "Verifies that every stored cursor record maps to an existing activity entity.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "routes",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对孤立无主游标的检测，已删或缺失活动的残留游标将静默滞留。",
            "en": "Loses detection of orphaned progress cursors detached from any existing activity.",
        },
    },
    "cursor.uncertain": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "在遗留建议模式（rules<5）及维护建议流中，标出仍携带历史停点 uncertainties 的游标。",
            "en": "Flags cursors carrying unresolved historical stop-point uncertainties in advisory doctor mode (rules<5) and maintenance advisories.",
        },
        "tier": {
            "severity": "REVIEW",
            "family": "routes",
            "retirement_policy": "advisory_retention",
        },
        "loss_if_removed": {
            "zh": "失去对历史停点歧义游标的显式复核提示，增加恢复续学误判风险。",
            "en": "Loses explicit review reminders for ambiguous historical cursor positions during resume.",
        },
    },
    "activity.orphan": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "校验每条 activity 的 course_id 是否解析到真实存在的课程。",
            "en": "Verifies that every activity's course_id resolves to an existing course.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "references",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对缺失所属课程的孤立活动检测，导致课程进度与视图统计失真。",
            "en": "Loses detection of orphaned activities whose parent course is missing.",
        },
    },
    "source.missing": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "校验课程 source_ids 列表中的每项教材/资料引用是否均存在于账本。",
            "en": "Verifies that every source_id referenced by a course resolves to an existing source record.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "references",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对课程挂接缺失教材源的断链检查。",
            "en": "Loses detection of broken course-to-source references.",
        },
    },
    "teacher.missing": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "校验课程声明的 teacher_id（若非空）是否指向真实存在的 teacher 记录。",
            "en": "Verifies that a course's declared teacher_id, when set, resolves to an existing teacher record.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "references",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对课程绑定缺失教师画像的引用完整性检查。",
            "en": "Loses referential integrity checks for courses bound to missing teacher records.",
        },
    },
    "alias.broken": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "校验每条 alias 的 kind 与 target_id 是否合法且指向真实存在的目标对象。",
            "en": "Verifies that every alias carries a valid target kind and resolves to an existing target_id.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "references",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对失效别名指针或非法目标类型的诊断能力。",
            "en": "Loses detection of broken or malformed alias target pointers.",
        },
    },
    "group.multiple_active": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "在 rules<6 兼容口径下校验实例中最多只存在一个 active 学习组（rules6 起允许并发活跃组，仍保留用于历史重放与核清护栏）。",
            "en": "Verifies under pre-rules6 compatibility (CURRENT < 6) that at most one group is active; retained for legacy replay and reconciliation checks.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "groups",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对 pre-rules6 历史状态与迁移核清中多活跃组冲突的检测。",
            "en": "Loses pre-rules6 detection of conflicting multiple active groups during replay or reconciliation.",
        },
    },
    "group.missing_member": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "校验每个 group 的 members 列表中的所有成员课程 ID 是否真实存在。",
            "en": "Verifies that every course identity listed in a group's members resolves to an existing course.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "groups",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对课程组包含幽灵成员课程的引用检测。",
            "en": "Loses detection of missing member courses inside a group.",
        },
    },
    "activity.capacity": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "校验每门课程处于 ongoing/pending_close 状态的 lesson（<=3）与 exercise（<=2）并发容量上限。",
            "en": "Verifies per-course active (ongoing or pending_close) capacity limits of at most 3 lessons and 2 exercises.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "groups",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对存量状态或迁移核清超额开启并行课次/练习的兜底拦截。",
            "en": "Loses stored-state detection of courses exceeding active lesson or exercise concurrency limits.",
        },
    },
    "teaching.invalid_ready_claim": {
        "owner": "service/context_teach.py",
        "governs": {
            "zh": "校验声称 active 且 readiness=ready 的教材型课堂会话是否真正满足 Scope、Preparation、Scan 与逐页交付闭环。",
            "en": "Verifies that any active textbook session claiming readiness='ready' satisfies full scope, preparation, scan, and page-delivery closure.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "teaching",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对“未备齐教材源码却已标就绪”假就绪会话的静态核验。",
            "en": "Loses detection of sessions falsely claiming ready status without complete source and page delivery evidence.",
        },
    },
    "review.broken_evidence": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "校验非 history_only 的 review 判评记录是否同时关联真实存在的 attempt 与已冻结 criterion。",
            "en": "Verifies that every non-history-only review resolves both its attempt_id and frozen criterion_id.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "learning_history",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对缺乏原答或判据依据的悬空判评记录的检测。",
            "en": "Loses detection of unbacked review records missing their underlying attempt or criterion.",
        },
    },
    "exam.missing_submission": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "校验已交卷/已批改/已结算的 non-history_only 考试是否关联真实存在的 attempt 提交记录。",
            "en": "Verifies that every non-history-only exam in submitted, graded, or settled status references an existing attempt.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "learning_history",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对无实际交卷载体却已出分的异常考试记录的检测。",
            "en": "Loses detection of scored or settled exam records lacking an actual attempt submission.",
        },
    },
    "exam.bank_inventory": {
        "owner": "domains/course/learning.py",
        "governs": {
            "zh": "在周期检查后评估活跃组题库未考卷存量是否低于阈值，并在维护建议流及旧版建议模式发出补库提醒。",
            "en": "Checks whether an active group's exam_bank unexamined-paper pool has fallen below threshold after a check cycle (surfaced in maintenance advisories and legacy advisory doctor runs).",
        },
        "tier": {
            "severity": "WARN",
            "family": "exam_inventory",
            "retirement_policy": "advisory_retention",
        },
        "loss_if_removed": {
            "zh": "失去对考卷题库余量不足的提前预警，易在临考周期断档。",
            "en": "Loses early replenishment warnings when an assessment bank pool drops below threshold.",
        },
    },
    "domain.history_unreconciled": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "在建议模式与维护建议流中提示仍标记 history_only 或 migration_requires_reconciliation 的保留域记录。",
            "en": "Surfaces domain records marked history_only or migration_requires_reconciliation in advisory mode and maintenance advisories.",
        },
        "tier": {
            "severity": "REVIEW",
            "family": "domain_references",
            "retirement_policy": "advisory_retention",
        },
        "loss_if_removed": {
            "zh": "失去对尚未晋升为现役记录的迁移保留证据的待核清清单。",
            "en": "Loses the review queue for preserved historical domain evidence awaiting reconciliation.",
        },
    },
    "domain.broken_reference": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "校验 20 类活动域实体外键（_DOMAIN_LINKS）、method_use/feedback 方法与证据引用、knowledge_note 同课/跨源约束及快照链（_SNAPSHOT_LINKS）。",
            "en": "Verifies active domain foreign keys (_DOMAIN_LINKS), method_use/feedback method and source refs, knowledge_note ownership rules, and snapshot links (_SNAPSHOT_LINKS).",
        },
        "tier": {
            "severity": "FAIL",
            "family": "domain_references",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去全学习域跨实体引用断链与快照不变量守卫，云端边界亦无法复用该核验。",
            "en": "Loses cross-entity referential integrity checks across domain and snapshot records, including cloud reference validation.",
        },
    },
    "retest.unbacked_result": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "校验旧式抽查计划 results 条目（未走 episode/credit_ref 时）是否关联包含对应 problem_id 评分的真实 review。",
            "en": "Verifies that legacy retest_plan slot results (without episode or credit_ref) resolve to an actual review containing that problem_id rating.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "domain_references",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对旧式抽查计划虚挂或失配评分结果的检测。",
            "en": "Loses detection of retest plan slot results lacking an actual problem review.",
        },
    },
    "exam.orphan_reinforcement": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "校验每条 exam_reinforcement 考后巩固记录是否能回溯到同标识的源考试 exam 记录。",
            "en": "Verifies that every exam_reinforcement record resolves to its originating exam entity of the same identity.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "domain_references",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对脱离源考试的孤立考后强化记录的检测。",
            "en": "Loses detection of orphaned exam reinforcement records detached from any originating exam.",
        },
    },
    "planning.missing_course": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "校验状态为 accepted 的 learning_plan 所列全部课程是否已真实创建且 initial_plan_ref 指向该计划。",
            "en": "Verifies that every course listed in an accepted learning_plan exists and links back via initial_plan_ref.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "domain_references",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对已批准学习计划却未落地对应课程或反向指针失联的核验。",
            "en": "Loses detection of accepted learning plans whose resulting courses or back-references are missing.",
        },
    },
    "migration.invalid_reconciliation": {
        "owner": "domains/governance/reconciliation.py",
        "governs": {
            "zh": "校验每条 reconciliation 核清记录的目标类型、目标存在性及 future_permission=='none' 约束。",
            "en": "Verifies that every reconciliation record targets an allowed existing entity and enforces future_permission=='none'.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "domain_references",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对历史核清记录越权发放未来许可或目标失联的防线。",
            "en": "Loses detection of invalid reconciliation targets or unauthorized future permission grants.",
        },
    },
    "migration.invalid_saved_body_recovery": {
        "owner": "domains/course/migration_recovery.py",
        "governs": {
            "zh": "校验 saved-body 恢复记录是否精确绑定保留正文摘要、无重判标记与当轮学生 ticket 决策。",
            "en": "Verifies that a saved-body migration_recovery record binds the retained excerpt SHA-256, historical_regrading=False, and matching current-session student ticket.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "domain_references",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对“仅重呈已保存正文”恢复证据链与正文哈希绑定的校验。",
            "en": "Loses integrity verification of saved-body excerpt hashes and bound session tickets during recovery.",
        },
    },
    "migration.invalid_restatement": {
        "owner": "domains/course/migration_recovery.py",
        "governs": {
            "zh": "校验原地重述（new_restatement_at_saved_position）恢复记录是否保留原游标摘要、禁重造历史正文并绑定当轮学生 ticket。",
            "en": "Verifies that a new_restatement_at_saved_position recovery binds preserved_cursor before_sha256, forbids historical regrading/body recreation, and matches the student ticket.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "domain_references",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对原地重述迁移记录篡改旧游标或脱离学生授权票据的检测。",
            "en": "Loses detection of tampered preserved cursors or unbound tickets in restatement recoveries.",
        },
    },
    "migration.invalid_issue_recovery": {
        "owner": "domains/course/migration_recovery.py",
        "governs": {
            "zh": "校验遗留问题节恢复（legacy_issue_sections_v1）是否精确绑定原始字节 blob_sha256、去重 issue_ids 及无未来许可。",
            "en": "Verifies that legacy_issue_sections_v1 recoveries bind retained legacy_file blob_sha256, unique issue_ids, historical_regrading=False, and future_permission='none'.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "domain_references",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对旧版问题日志恢复记录与原始字节指纹一致性的核验。",
            "en": "Loses cryptographic byte-binding verification for recovered legacy issue sections.",
        },
    },
    "migration.invalid_recovery": {
        "owner": "domains/course/migration_recovery.py",
        "governs": {
            "zh": "校验通用 migration_recovery 记录是否绑定有效目标对象（exercise/mistake/cursor/question）、evidence_refs、禁重判与 future_permission=='none'。",
            "en": "Verifies that general migration_recovery records bind an allowed existing target, non-empty evidence_refs, historical_regrading=False, and future_permission='none'.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "domain_references",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对迁移恢复记录无依据或越权改写历史评分/许可的兜底校验。",
            "en": "Loses baseline validation of recovery targets, evidence references, and no-regrading constraints.",
        },
    },
    "exchange.invalid_envelope": {
        "owner": "domains/bridges/exchange.py",
        "governs": {
            "zh": "校验非 history_only 的外部交换 contribution 是否符合 t2ag.exchange.v1 信封结构与 content_sha256 哈希。",
            "en": "Verifies that every non-history-only contribution satisfies the t2ag.exchange.v1 envelope schema and content_sha256 digest.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "exchange",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对已落盘外部交换信封被损坏或哈希失配的检测。",
            "en": "Loses detection of corrupted or hash-mismatched stored exchange contribution envelopes.",
        },
    },
    "reading.invalid_contribution": {
        "owner": "domains/bridges/reading_bridge.py",
        "governs": {
            "zh": "校验阅读桥接 reading_contribution 载荷是否符合 reading.t2ag_contribution.v1 协议与 semantic_sha256 绑定。",
            "en": "Verifies that every stored reading_contribution payload satisfies the reading.t2ag_contribution.v1 wire contract and semantic_sha256 binding.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "exchange",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对阅读系统回传数据契约违规或载荷篡改的静态校验。",
            "en": "Loses stored wire-contract and semantic-hash validation for reading bridge contributions.",
        },
    },
    "cloud.invalid_record": {
        "owner": "domains/bridges/cloud.py",
        "governs": {
            "zh": "校验 cloud_event、cloud_directive、cloud_handoff 的不可变 T2AG-CLOUD-1 文本块解析一致性及云端事件路由校验。",
            "en": "Verifies immutable T2AG-CLOUD-1 block parsing and cloud event validation across cloud_event, cloud_directive, and cloud_handoff records.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "cloud",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对云端往来块原文与解析体不一致或路由/回执失效的检测。",
            "en": "Loses detection of inconsistent T2AG-CLOUD-1 raw blocks, routes, or validation receipts.",
        },
    },
    "lifecycle.unknown": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "校验 course、activity、reading 状态值是否在允许生命周期集合内（原生记录报 FAIL，legacy 保留记录报 REVIEW）。",
            "en": "Verifies that course, activity, and reading status values belong to their allowed lifecycle sets (FAIL for native records, REVIEW for legacy records).",
        },
        "tier": {
            "severity": "FAIL",
            "family": "lifecycles",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对非法或未识别生命周期状态的拦截与历史状态复核提示。",
            "en": "Loses detection of unknown or unrecognized lifecycle states on courses, activities, and readings.",
        },
    },
    "time.missing_original": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "校验带 corrects 更正指针的 timespan 时段记录是否指向真实存在的原 timespan。",
            "en": "Verifies that any timespan with a corrects pointer resolves to an existing original timespan.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "lifecycles",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对时段更正链悬空目标的检测，学时统计将无法追溯原记录。",
            "en": "Loses detection of timespan corrections pointing to missing original time records.",
        },
    },
    "projection.stale": {
        "owner": "projections/state.py",
        "governs": {
            "zh": "校验磁盘派生视图快照是否相对当前账本落后（通过 refresh(instance)['changed'] 检测）。",
            "en": "Verifies whether the derived on-disk state snapshot lags behind the current journal via refresh(instance)['changed'].",
        },
        "tier": {
            "severity": "WARN",
            "family": "projection",
            "retirement_policy": "advisory_retention",
        },
        "loss_if_removed": {
            "zh": "失去对派生视图/笔记页面过期需要刷新重建的温和提示。",
            "en": "Loses advisory warnings indicating that derived projections are stale and should be refreshed.",
        },
    },
    "issue.extraction_due": {
        "owner": "domains/governance/rules.py",
        "governs": {
            "zh": "校验出现 >=2 次但 playbook_status 仍为 pending/None 的系统问题单，督促给出规则提炼或明确不适用说明。",
            "en": "Flags system issues with at least two occurrences whose playbook_status remains pending or unset, requiring an extraction or non-applicability decision.",
        },
        "tier": {
            "severity": "WARN",
            "family": "issues",
            "retirement_policy": "advisory_retention",
        },
        "loss_if_removed": {
            "zh": "失去对重复发生却长期未决定是否沉淀为规则的治理问题提醒。",
            "en": "Loses reminders for recurring governance issues lacking a rule-extraction or non-applicability settlement.",
        },
    },
    "issue.failed_soft_remedy": {
        "owner": "domains/governance/rules.py",
        "governs": {
            "zh": "校验曾以 prose/context 软性处置并在基线后再次复发 >= STRIKE_LIMIT 次却未落地 check/tool 的问题单。",
            "en": "Verifies whether an issue previously settled with prose/context enforcement has recurred at least STRIKE_LIMIT times since baseline without landing a check/tool fix.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "issues",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对“纸面整改反复失效、必须机器落地”治理红线的自动告警。",
            "en": "Loses enforcement visibility when soft prose/context remedies fail repeatedly and require a program landing.",
        },
    },
    "issue.machine_landing_due": {
        "owner": "domains/governance/rules.py",
        "governs": {
            "zh": "校验累计发生 >= STRIKE_LIMIT + 1 次且尚未以 check/tool 方式关闭的系统问题单。",
            "en": "Verifies whether an issue has reached STRIKE_LIMIT + 1 total occurrences without achieving a resolved check/tool program landing.",
        },
        "tier": {
            "severity": "FAIL",
            "family": "issues",
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对高频复发系统缺陷（含未做过软性整改者）升级至程序落地的硬门告警。",
            "en": "Loses hard diagnostics requiring recurring system issues to land an actual check or tool safeguard.",
        },
    },
}


DOCTOR_FAMILY_SEMANTICS: dict[str, dict] = {
    "routes": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "课程当前活动路由与游标归属一致性（含遗留课程/游标不确定性提示）。",
            "en": "Course foreground activity routing and cursor-to-activity ownership, plus legacy uncertainty advisories.",
        },
        "tier": {
            "severity": "FAIL",
            "codes": ["route.invalid", "course.uncertain", "cursor.orphan", "cursor.uncertain"],
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "无法按 activity/course/cursor 变更增量检查课堂路由与游标完整性。",
            "en": "Loses incremental route and cursor integrity checks on activity, course, or cursor changes.",
        },
    },
    "references": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "核心实体基础引用（活动所属课程、课程教材源、教师与别名指针）。",
            "en": "Core entity referential integrity across activities, sources, teachers, and aliases.",
        },
        "tier": {
            "severity": "FAIL",
            "codes": ["activity.orphan", "source.missing", "teacher.missing", "alias.broken"],
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "核心课程结构断链将在增量和全量体检中失去覆盖。",
            "en": "Loses core referential integrity checks across courses, activities, sources, teachers, and aliases.",
        },
    },
    "groups": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "学习组活跃约束（pre-rules6）、成员课程存在性及单课并发课次/练习容量。",
            "en": "Group active constraints (pre-rules6), group member course resolution, and per-course active activity capacity.",
        },
        "tier": {
            "severity": "FAIL",
            "codes": ["group.multiple_active", "group.missing_member", "activity.capacity"],
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去课程组与单课并发容量不变量的受影响检查能力。",
            "en": "Loses group membership and per-course active capacity validation.",
        },
    },
    "teaching": {
        "owner": "service/context_teach.py",
        "governs": {
            "zh": "教材型活跃会话声明 ready 时的源码、范围、备课、扫描与页交付完整闭环。",
            "en": "Source, scope, preparation, scan, and page-delivery closure for active textbook sessions claiming ready.",
        },
        "tier": {
            "severity": "FAIL",
            "codes": ["teaching.invalid_ready_claim"],
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "无法在诊断层面独立验证课堂会话的就绪证据闭环。",
            "en": "Loses independent diagnostic verification of textbook teaching readiness closure.",
        },
    },
    "learning_history": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "学习判评（review）与正式考试（exam）对其提交载体与冻结判据的回溯完整性。",
            "en": "Back-reference integrity for non-history-only reviews and submitted/graded/settled exams.",
        },
        "tier": {
            "severity": "FAIL",
            "codes": ["review.broken_evidence", "exam.missing_submission"],
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对历史答题判评与考试交卷证据链缺失的静态审计。",
            "en": "Loses static checks ensuring reviews and settled exams point to actual attempts and criteria.",
        },
    },
    "domain_references": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "20 类域对象外键、结构化片段证据（委托 episode_evidence）、抽查/考试/规划回指及迁移恢复证据约束。",
            "en": "Domain foreign keys, structured episode evidence (delegated to episode_evidence), retest/exam/plan links, and migration recovery invariants.",
        },
        "tier": {
            "severity": "FAIL",
            "codes": [
                "domain.history_unreconciled",
                "domain.broken_reference",
                "retest.unbacked_result",
                "exam.orphan_reinforcement",
                "planning.missing_course",
                "migration.invalid_reconciliation",
                "migration.invalid_saved_body_recovery",
                "migration.invalid_restatement",
                "migration.invalid_issue_recovery",
                "migration.invalid_recovery",
            ],
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去跨域对象、复测归因及全部迁移恢复证据的统一完整性防线。",
            "en": "Loses unified integrity checks over domain links, structured episode references, and migration recoveries.",
        },
    },
    "authorization": {
        "owner": "domains/governance/contract.py",
        "governs": {
            "zh": "REL-030 保留的空操作兼容族（写侧由 ticket.issue/block.present/session.close 直接拒止），仅为 --changed 计划选择保留注册。",
            "en": "Retained no-op family from REL-030 kept registered for --changed check-plan compatibility; write-side gates enforce the underlying session/ticket states.",
        },
        "tier": {
            "severity": "NONE",
            "codes": [],
            "retirement_policy": "advisory_retention",
        },
        "loss_if_removed": {
            "zh": "移除注册会破坏依赖 CHECK_ORDER 与历史 check-plan 选择契约的调用方（特别是仅改动 block/ticket 时的受影响检查选择）。",
            "en": "Removing registration would break CHECK_ORDER compatibility and check-plan selection when only block or ticket kinds change.",
        },
    },
    "exchange": {
        "owner": "domains/bridges/exchange.py",
        "governs": {
            "zh": "外部桥接交换信封（t2ag.exchange.v1）与阅读桥接回传载荷（reading.t2ag_contribution.v1）的静态契约。",
            "en": "Stored envelope and wire-contract integrity for external bridge and reading contributions.",
        },
        "tier": {
            "severity": "FAIL",
            "codes": ["exchange.invalid_envelope", "reading.invalid_contribution"],
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对已入账外部与阅读贡献数据的结构及哈希复验。",
            "en": "Loses post-storage schema and hash verification for exchange and reading bridge contributions.",
        },
    },
    "cloud": {
        "owner": "domains/bridges/cloud.py",
        "governs": {
            "zh": "T2AG-CLOUD-1 云端事件、指令与交接记录的原文块不可变性与路由校验。",
            "en": "Immutable T2AG-CLOUD-1 raw block consistency and event route validation across cloud bridge records.",
        },
        "tier": {
            "severity": "FAIL",
            "codes": ["cloud.invalid_record"],
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对云端往来协议块一致性及应用凭证的独立校验。",
            "en": "Loses independent validation of stored T2AG-CLOUD-1 blocks, routes, and receipts.",
        },
    },
    "lifecycles": {
        "owner": "service/doctor.py",
        "governs": {
            "zh": "课程、活动、阅读对象的合法生命周期状态集与 timespan 更正链指针。",
            "en": "Allowed lifecycle statuses on courses, activities, and readings, plus timespan correction back-links.",
        },
        "tier": {
            "severity": "FAIL",
            "codes": ["lifecycle.unknown", "time.missing_original"],
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对非法状态流转及悬空学时更正记录的检查。",
            "en": "Loses validation of entity lifecycle states and timespan correction references.",
        },
    },
    "exam_inventory": {
        "owner": "domains/course/learning.py",
        "governs": {
            "zh": "活跃学习组题库未考卷存量阈值监控（仅于建议模式/维护建议中报告 WARN）。",
            "en": "Assessment pool inventory threshold monitoring for active groups (emits WARN only in advisory mode and maintenance advisories).",
        },
        "tier": {
            "severity": "WARN",
            "codes": ["exam.bank_inventory"],
            "retirement_policy": "advisory_retention",
        },
        "loss_if_removed": {
            "zh": "失去考试周期后题库库存不足的提醒信号。",
            "en": "Loses cycle-end low-inventory warnings for active group exam banks.",
        },
    },
    "projection": {
        "owner": "projections/state.py",
        "governs": {
            "zh": "检查磁盘派生快照是否相对账本变更过期（无实体触发器，全量检查或变更检查时评估）。",
            "en": "Checks whether derived on-disk state projections lag behind the journal (evaluated without entity triggers).",
        },
        "tier": {
            "severity": "WARN",
            "codes": ["projection.stale"],
            "retirement_policy": "advisory_retention",
        },
        "loss_if_removed": {
            "zh": "失去派生视图陈旧提示，维护者需自行比对修订号。",
            "en": "Loses diagnostic warnings when derived state snapshots are out of date.",
        },
    },
    "issues": {
        "owner": "domains/governance/rules.py",
        "governs": {
            "zh": "治理副链中系统问题单的复发升级硬门（软整改失效、程序落地到期）与提炼提醒。",
            "en": "System issue recurrence escalation gates (failed soft remedy and machine landing due) plus extraction advisories on the governance stream.",
        },
        "tier": {
            "severity": "FAIL",
            "codes": ["issue.extraction_due", "issue.failed_soft_remedy", "issue.machine_landing_due"],
            "retirement_policy": "hard_invariant",
        },
        "loss_if_removed": {
            "zh": "失去对重复出现系统缺陷未按 STRIKE_LIMIT 落地程序防线的自动阻断。",
            "en": "Loses automated governance failure signals when recurring issues exceed STRIKE_LIMIT without program landing.",
        },
    },
}


def _check_language(language: str) -> str:
    require(language in ("zh", "en"), "LANGUAGE", "Choose zh or en for doctor semantics.")
    return language


def _localized_check(code: str, entry: dict, language: str) -> dict:
    return {
        "code": code,
        "owner": entry["owner"],
        "governs": entry["governs"][language],
        "tier": deepcopy(entry["tier"]),
        "loss_if_removed": entry["loss_if_removed"][language],
    }


def _localized_family(family: str, entry: dict, language: str) -> dict:
    return {
        "family": family,
        "owner": entry["owner"],
        "governs": entry["governs"][language],
        "tier": deepcopy(entry["tier"]),
        "loss_if_removed": entry["loss_if_removed"][language],
    }


def get_doctor_semantics(code: str, *, language: str = "zh") -> dict:
    """Return localized four-question semantic metadata for one retained doctor check code."""
    lang = _check_language(language)
    entry = DOCTOR_CHECK_SEMANTICS.get(code)
    if entry is None:
        raise DomainError("UNKNOWN_DOCTOR_CODE", f"Unknown doctor check code: {code}")
    return {
        "schema_version": 1,
        "language": lang,
        **_localized_check(code, entry, lang),
    }


def list_doctor_semantics(*, language: str = "zh") -> dict:
    """Return localized four-question semantic metadata for all 34 retained checks and 13 families."""
    lang = _check_language(language)
    return {
        "schema_version": 1,
        "language": lang,
        "total_checks": len(DOCTOR_CHECK_SEMANTICS),
        "total_families": len(DOCTOR_FAMILY_SEMANTICS),
        "checks": {
            code: _localized_check(code, entry, lang)
            for code, entry in DOCTOR_CHECK_SEMANTICS.items()
        },
        "families": {
            family: _localized_family(family, entry, lang)
            for family, entry in DOCTOR_FAMILY_SEMANTICS.items()
        },
    }
