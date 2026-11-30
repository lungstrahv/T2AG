"""Read-only 4D comprehension granularity ruler and offline Fold Atlas exporter.

Never collapses the four independent axes into a single scalar score.
Only promptless independent evidence (``independent``) counts as ``verified``;
assisted work is marked ``assisted`` and unprobed dimensions remain honestly
``unprobed`` (or ``pending`` while a mistake retest cycle is still open).
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import html
import json
import os
from pathlib import Path
import re
import tempfile

from t2ag_next.core.digests import digest
from t2ag_next.core.journal import Journal
from t2ag_next.core.localization import resolve_language
from t2ag_next.core.model import DomainError, get, require
from t2ag_next.domains.course import episode_evidence, knowledge, knowledge_verification, retests
from t2ag_next.projections.lesson_log import _component, _safe_target


GRANULARITY_AXES = (
    'unpack_premise',
    'boundary_counterexample',
    'refute_specious',
    'delayed_retention',
)

DANGER_CELL_CODE = 'fluent_terse_unprobed_boundary'
ATLAS_MANIFEST_SCHEMA = 't2ag.comprehension-atlas-manifest.v1'
_RESERVED_COMPONENT = re.compile(r'^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])$', re.I)

_AXIS_LABELS = {
    'unpack_premise': {'zh': '前提拆解', 'en': 'Premise Unpacking'},
    'boundary_counterexample': {'zh': '边界与反例', 'en': 'Boundary & Counterexample'},
    'refute_specious': {'zh': '辨伪抗干扰', 'en': 'Refuting Specious Claims'},
    'delayed_retention': {'zh': '跨期独立保持', 'en': 'Delayed Retention'},
}

_AXIS_SHORT = {
    'unpack_premise': {'zh': '前提', 'en': 'Premise'},
    'boundary_counterexample': {'zh': '边界', 'en': 'Boundary'},
    'refute_specious': {'zh': '辨伪', 'en': 'Refute'},
    'delayed_retention': {'zh': '保持', 'en': 'Retention'},
}

_STATUS_LABELS = {
    'verified': {'zh': '✓ 独立实证', 'en': '✓ Verified'},
    'assisted': {'zh': '◐ 有助完成', 'en': '◐ Assisted'},
    'failed': {'zh': '✗ 错解/未过', 'en': '✗ Failed'},
    'pending': {'zh': '◷ 复测中', 'en': '◷ Pending'},
    'unprobed': {'zh': '○ 未探测', 'en': '○ Unprobed'},
}

_STATUS_ICONS = {
    'verified': '✓',
    'assisted': '◐',
    'failed': '✗',
    'pending': '◷',
    'unprobed': '○',
}

_UI_COPY = {
    'zh': {
        'page_title': '四维理解细度 Fold Atlas',
        'subtitle': '纯只读实证派生视图 · 绝不折叠为单一总分 · 仅无提示独立实证计为 verified',
        'filter_all': '全部节点',
        'filter_danger': '仅看盲区告警',
        'filter_activity': '活动总览',
        'filter_mistake': '错题与知识点',
        'legend_solid': '实线：>= 2 维独立实证且无未闭失效',
        'legend_dashed': '虚线：存在未探测盲区或活跃错题',
        'legend_danger': '盲区告警：判对且独立，但边界/辨伪未探测',
        'left_heading': '知识网络与分叉拓扑',
        'right_heading': '四维向量条与实证溯源检查器',
        'empty_nodes': '本课程暂无可展示的课堂、习题或错题实证节点。',
        'select_prompt': '点击左侧拓扑中的任意节点，查看四维理解向量、盲区提示、学生原答摘录与教学讲义链接。',
        'node_type_labels': {
            'activity': '课程活动',
            'block': '讲解块',
            'problem': '习题/变式',
            'mistake': '错题知识点',
            'keystone': '关键推理',
            'milestone': '项目里程碑',
        },
        'verdict_label': '当前判定',
        'independence_label': '独立性',
        'indep_true': '无提示独立完成',
        'indep_false': '非独立 / 有帮助或待复核',
        'indep_unknown': '未核实独立性',
        'source_label': '实证来源',
        'source_names': {
            'declared_vector': '显式向量声明 (declared_vector)',
            'attributed_saved_record': '历史实证忠实归因 (attributed_saved_record)',
            'mixed': '混合来源 (declared_vector + attributed_saved_record)',
            'none': '暂无实证记录',
        },
        'danger_title': '「学生精熟 × 模型数据薄」盲区告警',
        'danger_body': '该节点已获判 correct 且独立完成，但以下边界维度尚未探测：',
        'axes_heading': '四维细度向量（独立呈示，不折叠总分）',
        'prereq_heading': '前置依赖与分叉关联',
        'prereq_label': '前置依赖',
        'fork_label': '关联分叉',
        'none_label': '暂无',
        'excerpts_heading': '学生原答与自举实证摘录',
        'links_heading': '关联阅读与实验入口',
        'link_teaching': '讲义正文 (teaching_log.md)',
        'link_record': '学习记录 (learning_record.md)',
        'link_lab_prefix': '交互实验: ',
        'status_names': {
            'verified': '独立实证 (verified)',
            'assisted': '有助完成 (assisted)',
            'failed': '错解/未过 (failed)',
            'pending': '周期复测中 (pending)',
            'unprobed': '尚未探测 (unprobed)',
        },
        'edge_labels': {
            'sequence': '课序',
            'contains': '包含',
            'origin': '溯源',
            'variant': '变式',
            'prereq': '前置',
            'knowledge': '关联',
        },
        'badge_danger': '! 盲区',
        'badge_fork': '⑂ 分叉',
        'badge_prereq': '↳ 前置',
        'verdict_names': {
            'correct': 'correct（正确）',
            'incorrect': 'incorrect（错误）',
            'partial': 'partial（部分）',
            'uncertain': 'uncertain（未定）',
        },
        'no_verdict': '未作答/待评',
    },
    'en': {
        'page_title': '4D Comprehension Granularity Fold Atlas',
        'subtitle': 'Read-only derived evidence surface · Never collapsed to one score · Only independent evidence counts as verified',
        'filter_all': 'All Nodes',
        'filter_danger': 'Blind Spots Only',
        'filter_activity': 'Activities',
        'filter_mistake': 'Mistakes & Concepts',
        'legend_solid': 'Solid: >= 2 verified axes & no unclosed failure',
        'legend_dashed': 'Dashed: unprobed blind spot or active mistake',
        'legend_danger': 'Danger cell: correct & independent, boundary/refute unprobed',
        'left_heading': 'Knowledge Network & Fork Topology',
        'right_heading': '4D Vector Bars & Evidence Inspector',
        'empty_nodes': 'No lesson, exercise, or mistake evidence nodes exist for this course yet.',
        'select_prompt': 'Select any node on the left topology to inspect its 4D granularity bars, blind-spot alerts, saved learner excerpts, and links.',
        'node_type_labels': {
            'activity': 'Activity',
            'block': 'Lesson Block',
            'problem': 'Problem / Variant',
            'mistake': 'Mistake Point',
            'keystone': 'Keystone',
            'milestone': 'Milestone',
        },
        'verdict_label': 'Verdict',
        'independence_label': 'Independence',
        'indep_true': 'Independent (unassisted)',
        'indep_false': 'Assisted / non-independent',
        'indep_unknown': 'Independence unverified',
        'source_label': 'Evidence Source',
        'source_names': {
            'declared_vector': 'Explicit vector (declared_vector)',
            'attributed_saved_record': 'Attributed saved records (attributed_saved_record)',
            'mixed': 'Mixed (declared_vector + attributed_saved_record)',
            'none': 'No recorded evidence',
        },
        'danger_title': 'Fluent-Terse Unprobed-Boundary Alert',
        'danger_body': 'Judged correct and independent, yet the following boundary axes remain unprobed:',
        'axes_heading': '4D Granularity Vector (non-collapsed)',
        'prereq_heading': 'Prerequisites & Fork Links',
        'prereq_label': 'Prerequisites',
        'fork_label': 'Forks / Branches',
        'none_label': 'None',
        'excerpts_heading': 'Saved Learner Answers & Counterexample Excerpts',
        'links_heading': 'Related Handouts & Labs',
        'link_teaching': 'Lesson Handout (teaching_log.md)',
        'link_record': 'Learning Record (learning_record.md)',
        'link_lab_prefix': 'Interactive Lab: ',
        'status_names': {
            'verified': 'Verified (independent)',
            'assisted': 'Assisted (not independent)',
            'failed': 'Failed / Incorrect',
            'pending': 'Pending periodic retest',
            'unprobed': 'Unprobed',
        },
        'edge_labels': {
            'sequence': 'seq',
            'contains': 'has',
            'origin': 'origin',
            'variant': 'variant',
            'prereq': 'prereq',
            'knowledge': 'link',
        },
        'badge_danger': '! Blind',
        'badge_fork': 'Y Fork',
        'badge_prereq': '<- Pre',
        'verdict_names': {
            'correct': 'correct',
            'incorrect': 'incorrect',
            'partial': 'partial',
            'uncertain': 'uncertain',
        },
        'no_verdict': 'unassessed',
    },
}


def _sha256(data: bytes | str) -> str:
    raw = data.encode('utf-8') if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


def _rows(state: dict, kind: str):
    return ((entry['id'], entry['data']) for entry in state.get('objects', {}).values() if entry.get('kind') == kind)


def _versions(state: dict, kind: str) -> dict[str, int]:
    return {entry['id']: entry.get('version', 0) for entry in state.get('objects', {}).values() if entry.get('kind') == kind}


def _safe_course_dir(course_id: str) -> str:
    return _component(course_id, course=True)


def _safe_dir(target: Path):
    for path in (target, *target.parents):
        require(
            not path.is_symlink() and not (path.exists() and getattr(path.lstat(), 'st_file_attributes', 0) & 0x400),
            'VIEW_PATH',
            'Export directories cannot traverse symlinks or reparse points.',
        )
    require(not target.exists() or target.is_dir(), 'VIEW_PATH', 'The export directory path must be a directory.')


def _safe_activity_candidates(course_id: str, activity_id: str) -> list[str]:
    namespaced = activity_id.startswith(course_id + '/')
    local = activity_id[len(course_id) + 1:] if namespaced else activity_id
    candidates = []
    if local:
        canonical = _component(local, force=not namespaced, identity='activity:' + activity_id)
        candidates.append(canonical)
        if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', local) and not _RESERVED_COMPONENT.fullmatch(local):
            if local not in candidates:
                candidates.append(local)
    return candidates


def _clip(text: str | None, limit: int = 240) -> str:
    if not isinstance(text, str):
        return ''
    clean = ' '.join(text.split())
    if len(clean) <= limit:
        return clean
    return clean[: max(0, limit - 1)].rstrip() + '…'


def _blank_axis(status: str = 'unprobed') -> dict:
    return {
        'status': status,
        'evidence_source': None,
        'evidence_refs': [],
        'detail': None,
    }


def _blank_vector() -> dict[str, dict]:
    return {axis: _blank_axis() for axis in GRANULARITY_AXES}


def _rollup_status(statuses: list[str]) -> str:
    if not statuses:
        return 'unprobed'
    if 'failed' in statuses:
        return 'failed'
    if 'verified' in statuses:
        return 'verified'
    if 'assisted' in statuses:
        return 'assisted'
    if 'pending' in statuses:
        return 'pending'
    return 'unprobed'


def _merge_evidence_source(sources: set[str | None]) -> str:
    real = {s for s in sources if s in {'declared_vector', 'attributed_saved_record'}}
    if not real:
        return 'none'
    if len(real) == 1:
        return next(iter(real))
    return 'mixed'


def _episode_instant(basis: dict | None, parent: dict | None = None):
    if basis:
        occ = basis.get('occurred') or {}
        if occ.get('quality') in {'observed', 'reported'}:
            parsed = episode_evidence._instant(occ.get('at'))
            if parsed is not None:
                return parsed
    if parent:
        for field in ('submitted_at', 'occurred_at', 'verified_at'):
            parsed = episode_evidence._instant(parent.get(field))
            if parsed is not None:
                return parsed
    return None


def _episode_independence(state: dict, episode: dict, ep_report: dict, basis: dict | None) -> tuple[bool | None, bool]:
    """Return (is_independent, is_assisted) without inventing unrecorded proof."""
    indep_state = ep_report.get('independent')
    if indep_state == 'verified':
        return True, False
    if indep_state == 'disproved':
        return False, True

    assessment = ep_report.get('assessment') or {}
    if not assessment.get('effective'):
        return None, False

    kind = episode.get('kind')
    parent = (basis or {}).get('parent') or {}
    if kind == 'attempt':
        if parent.get('history_only') or parent.get('migration_requires_reconciliation'):
            return None, False
        pid = episode.get('problem_id')
        assist = (parent.get('assistance') or {}).get(pid, {})
        hist_indep = assessment.get('historical_independent')
        hist_class = assessment.get('historical_evidence_class')
        if (
            hist_indep is True
            and hist_class == 'independent'
            and assist.get('level') in (None, 'none')
            and not assist.get('polluted')
            and not assist.get('history_unknown')
        ):
            return True, False
        if (
            hist_class == 'assisted'
            or assist.get('level') not in (None, 'none', 'legacy_unknown')
            or assist.get('polluted')
        ):
            return False, True
        return None, False

    if kind == 'block':
        hist_class = assessment.get('historical_evidence_class')
        hist_indep = assessment.get('historical_independent')
        if hist_class == 'retrospective_evaluation' or hist_indep is False:
            return False, True
        return None, False

    return None, False


def _episode_process_independent(ep_report: dict, is_indep: bool | None, is_assisted: bool) -> bool:
    """True when the process/help record itself shows unassisted work, even if verdict was incorrect."""
    if is_indep is True:
        return True
    if is_assisted:
        return False
    vec = ep_report.get('effective_vector') or {}
    if vec:
        ind = episode_evidence.independence(vec)
        if ind == 'verified':
            return True
        if ind == 'disproved':
            return False
    return False


def _evaluate_episode(state: dict, episode: dict, *, transformation: str | None = None, source_role: str | None = None) -> dict:
    """Derive 4D vector and independence classification for one episode without mutation."""
    ep_report = episode_evidence.read_episode(state, episode)
    basis = episode_evidence.answer_basis(state, episode)
    assessment = ep_report.get('assessment') or {}
    vec = ep_report.get('effective_vector') if assessment.get('effective') else None
    verdict = (vec or {}).get('result', {}).get('verdict')
    is_indep, is_assisted = _episode_independence(state, episode, ep_report, basis)
    process_indep = _episode_process_independent(ep_report, is_indep, is_assisted)

    vector = _blank_vector()
    ep_ref = episode_evidence._answer_ref(episode)

    def apply_axis(axis: str, status: str, source: str, refs: list | None = None, detail: str | None = None):
        current = vector[axis]
        # Declared vectors take priority over attributed inferences on the same episode.
        if current['evidence_source'] == 'declared_vector' and source != 'declared_vector':
            return
        merged_refs = list(refs) if refs else [ep_ref]
        vector[axis] = {
            'status': status,
            'evidence_source': source,
            'evidence_refs': merged_refs,
            'detail': detail,
        }

    if vec is not None:
        understanding = vec.get('understanding') or {}
        # 1. Direct declared_vector axes
        for axis in ('unpack_premise', 'boundary_counterexample', 'refute_specious'):
            claim = understanding.get(axis) or {}
            c_status = claim.get('status')
            if c_status == 'verified':
                resolved = 'verified' if process_indep else ('assisted' if is_assisted else 'unprobed')
                if resolved != 'unprobed':
                    apply_axis(axis, resolved, 'declared_vector', claim.get('evidence_refs'), f'understanding.{axis}')
            elif c_status == 'failed':
                apply_axis(axis, 'failed', 'declared_vector', claim.get('evidence_refs'), f'understanding.{axis}')

        # 2. Attributed from legacy understanding abilities (explain_basis / identify_error)
        basis_claim = understanding.get('explain_basis') or {}
        if basis_claim.get('status') == 'verified' and vector['unpack_premise']['evidence_source'] != 'declared_vector':
            resolved = 'verified' if process_indep else ('assisted' if is_assisted else 'unprobed')
            if resolved != 'unprobed':
                apply_axis('unpack_premise', resolved, 'attributed_saved_record', basis_claim.get('evidence_refs'), 'explain_basis')
        elif basis_claim.get('status') == 'failed' and vector['unpack_premise']['evidence_source'] != 'declared_vector':
            apply_axis('unpack_premise', 'failed', 'attributed_saved_record', basis_claim.get('evidence_refs'), 'explain_basis')

        err_claim = understanding.get('identify_error') or {}
        if err_claim.get('status') == 'verified' and vector['refute_specious']['evidence_source'] != 'declared_vector':
            resolved = 'verified' if process_indep else ('assisted' if is_assisted else 'unprobed')
            if resolved != 'unprobed':
                apply_axis('refute_specious', resolved, 'attributed_saved_record', err_claim.get('evidence_refs'), 'identify_error')
        elif err_claim.get('status') == 'failed' and vector['refute_specious']['evidence_source'] != 'declared_vector':
            apply_axis('refute_specious', 'failed', 'attributed_saved_record', err_claim.get('evidence_refs'), 'identify_error')

        # 3. Attributed from controlled variant transformation
        transform_axis = {
            'condition': 'unpack_premise',
            'boundary': 'boundary_counterexample',
            'example': 'boundary_counterexample',
            'diagnose': 'refute_specious',
        }.get(transformation or '')
        if transform_axis and vector[transform_axis]['evidence_source'] != 'declared_vector':
            if verdict == 'correct' and is_indep is True:
                apply_axis(transform_axis, 'verified', 'attributed_saved_record', ep_report.get('evidence_refs'), f'variant:{transformation}')
            elif is_assisted and verdict in {'correct', 'partial'}:
                apply_axis(transform_axis, 'assisted', 'attributed_saved_record', ep_report.get('evidence_refs'), f'variant:{transformation}')
            elif verdict in {'incorrect', 'partial'}:
                apply_axis(transform_axis, 'failed', 'attributed_saved_record', ep_report.get('evidence_refs'), f'variant:{transformation}')

        # 4. Attributed from independent core-concept block (definition/theorem/proof)
        if episode.get('kind') == 'block' and source_role in {'definition', 'theorem', 'proof'}:
            if vector['unpack_premise']['evidence_source'] is None:
                if verdict == 'correct' and is_indep is True:
                    apply_axis('unpack_premise', 'verified', 'attributed_saved_record', ep_report.get('evidence_refs'), f'block:{source_role}')
                elif is_assisted and verdict in {'correct', 'partial'}:
                    apply_axis('unpack_premise', 'assisted', 'attributed_saved_record', ep_report.get('evidence_refs'), f'block:{source_role}')
                elif verdict == 'incorrect':
                    apply_axis('unpack_premise', 'failed', 'attributed_saved_record', ep_report.get('evidence_refs'), f'block:{source_role}')

    answer_text = ''
    if basis and basis.get('answer'):
        ans = basis['answer']
        answer_text = str(ans.get('answer') or ans.get('text') or '')

    return {
        'episode': deepcopy(episode),
        'ep_report': ep_report,
        'basis': basis,
        'verdict': verdict,
        'independent': is_indep,
        'assisted': is_assisted,
        'vector': vector,
        'instant': _episode_instant(basis, (basis or {}).get('parent')),
        'answer_text': answer_text,
        'evidence_refs': ep_report.get('evidence_refs', []),
    }


def _combine_node_axes(items: list[dict], *, chronological: bool = False) -> tuple[dict[str, dict], str]:
    """Combine multiple episode vectors into one node's 4D vector without hiding gaps."""
    combined = _blank_vector()
    sources = set()
    for axis in GRANULARITY_AXES:
        axis_entries = [item[axis] for item in items if item.get(axis) and item[axis]['status'] != 'unprobed']
        if not axis_entries:
            continue
        if chronological:
            # For one mistake/concept remediated over time, the latest settled entry wins,
            # while a prior declared_vector is retained if nothing superseded it.
            chosen = axis_entries[-1]
            status = chosen['status']
            ev_source = chosen['evidence_source']
            refs = []
            for entry in axis_entries:
                for ref in entry.get('evidence_refs', []):
                    if ref not in refs:
                        refs.append(ref)
            detail = chosen.get('detail')
        else:
            statuses = [entry['status'] for entry in axis_entries]
            status = _rollup_status(statuses)
            matching = [entry for entry in axis_entries if entry['status'] == status]
            ev_source = 'declared_vector' if any(e.get('evidence_source') == 'declared_vector' for e in matching) else (
                matching[0].get('evidence_source') if matching else None
            )
            refs = []
            for entry in matching:
                for ref in entry.get('evidence_refs', []):
                    if ref not in refs:
                        refs.append(ref)
            detail = matching[-1].get('detail') if matching else None
        if ev_source:
            sources.add(ev_source)
        combined[axis] = {
            'status': status,
            'evidence_source': ev_source,
            'evidence_refs': refs,
            'detail': detail,
        }
    return combined, _merge_evidence_source(sources)


def _discover_export_links(instance: Path | None, course_id: str, activities: dict[str, dict]) -> tuple[dict[str, dict], list[dict]]:
    """Find actually existing relative links under <instance>/exports/<safe_course>/."""
    if instance is None:
        return {}, []
    root = Path(instance)
    safe_course = _safe_course_dir(course_id)
    course_export = root / 'exports' / safe_course
    if not course_export.is_dir():
        return {}, []
    try:
        _safe_dir(course_export)
    except DomainError:
        return {}, []

    links_by_activity: dict[str, dict] = {}
    all_labs: list[dict] = []
    seen_labs: set[str] = set()

    def scan_labs(lab_dir: Path, activity_id: str | None):
        if not lab_dir.is_dir():
            return []
        try:
            _safe_dir(lab_dir)
        except DomainError:
            return []
        found = []
        for entry in sorted(lab_dir.iterdir(), key=lambda p: p.name):
            if entry.suffix.lower() != '.html' or not entry.is_file():
                continue
            try:
                _safe_target(entry)
            except DomainError:
                continue
            rel = entry.relative_to(course_export).as_posix()
            item = {'slug': entry.stem, 'path': rel, 'activity_id': activity_id}
            found.append(item)
            if rel not in seen_labs:
                seen_labs.add(rel)
                all_labs.append(item)
        return found

    for aid in sorted(activities):
        act_links = {'teaching_log': None, 'learning_record': None, 'labs': []}
        for candidate in _safe_activity_candidates(course_id, aid):
            act_dir = course_export / candidate
            if not act_dir.is_dir():
                continue
            try:
                _safe_dir(act_dir)
            except DomainError:
                continue
            for key_name, filename in (('teaching_log', 'teaching_log.md'), ('learning_record', 'learning_record.md')):
                fpath = act_dir / filename
                if fpath.is_file() and act_links[key_name] is None:
                    try:
                        _safe_target(fpath)
                        act_links[key_name] = fpath.relative_to(course_export).as_posix()
                    except DomainError:
                        pass
            act_links['labs'].extend(scan_labs(act_dir / 'labs', aid))
        links_by_activity[aid] = act_links

    scan_labs(course_export / 'labs', None)
    return links_by_activity, all_labs


def _finalize_node(node: dict) -> dict:
    vec = node['vector']
    verified_count = sum(1 for axis in GRANULARITY_AXES if vec[axis]['status'] == 'verified')
    has_failure = any(vec[axis]['status'] == 'failed' for axis in GRANULARITY_AXES) or node.get('verdict') == 'incorrect'
    has_active_mistake = bool(node.get('has_active_mistake'))
    unprobed_boundaries = [
        axis for axis in ('boundary_counterexample', 'refute_specious')
        if vec[axis]['status'] == 'unprobed'
    ]
    danger_cell = (
        DANGER_CELL_CODE
        if node.get('verdict') == 'correct' and node.get('independent') is True and unprobed_boundaries
        else None
    )
    solid = verified_count >= 2 and not has_failure and not has_active_mistake
    node['verified_axis_count'] = verified_count
    node['has_unclosed_failure'] = has_failure
    node['border_style'] = 'solid' if solid else 'dashed'
    node['danger_cell'] = danger_cell
    node['unprobed_boundaries'] = unprobed_boundaries
    return node


def _mistake_retest_retention(state: dict, mistake_id: str, mistake: dict) -> tuple[str, list[dict], list[dict]]:
    """Evaluate delayed_retention status and retest variant observations from mistake.retests."""
    retests_list = [
        row for row in (mistake.get('retests') or [])
        if isinstance(row, dict) and row.get('settlement_status') != 'voided_before_settlement'
    ]
    pending_settlement = mistake.get('pending_settlement') or {}
    pending_credit = pending_settlement.get('credit_id')
    settled_rows = []
    has_unsettled = False
    retest_variant_vectors = []

    for row in retests_list:
        episode = retests._credit_episode(state, row)
        ep_eval = _evaluate_episode(
            state,
            episode,
            transformation=(get(state, 'variant', row['variant_id'], False) or {}).get('transformation') if row.get('variant_id') else None,
        ) if episode else None

        if ep_eval and (ep_eval['ep_report'].get('assessment') or {}).get('effective'):
            retest_variant_vectors.append(ep_eval['vector'])

        is_settled = row.get('settled')
        if is_settled is False or (pending_credit and row.get('credit_id') == pending_credit):
            has_unsettled = True
            continue
        if ep_eval and 'withdrawn' in ep_eval['ep_report'].get('pending', []):
            continue
        settled_rows.append((row, ep_eval))

    if mistake.get('status') == 'maintenance':
        refs = [{'kind': 'mistake', 'id': mistake_id}]
        return 'verified', refs, retest_variant_vectors

    if settled_rows:
        last_row, last_eval = settled_rows[-1]
        refs = [{'kind': 'mistake', 'id': mistake_id}]
        if last_eval and last_eval['episode']:
            refs.append(episode_evidence._answer_ref(last_eval['episode']))
        if last_eval and (last_eval['ep_report'].get('assessment') or {}).get('effective'):
            verdict = last_eval['verdict']
            is_indep = last_eval['independent'] is True
            is_assisted = last_eval['assisted']
        else:
            verdict = {'wrong': 'incorrect'}.get(last_row.get('result'), last_row.get('result'))
            is_indep = last_row.get('independent') is True
            is_assisted = False
            if last_row.get('attempt_id') and last_row.get('problem_id'):
                att = get(state, 'attempt', last_row['attempt_id'], False) or {}
                assist = (att.get('assistance') or {}).get(last_row['problem_id'], {})
                if assist.get('level') not in (None, 'none', 'legacy_unknown') or assist.get('polluted'):
                    is_assisted = True
        if verdict == 'correct' and is_indep:
            return 'verified', refs, retest_variant_vectors
        if is_assisted and verdict in {'correct', 'partial'}:
            return 'assisted', refs, retest_variant_vectors
        if verdict in {'incorrect', 'wrong'}:
            return 'failed', refs, retest_variant_vectors
        if verdict == 'partial':
            return ('failed' if mistake.get('status') == 'aged' else 'pending'), refs, retest_variant_vectors

    if has_unsettled or mistake.get('status') in {'active', 'aged'}:
        return 'pending', [{'kind': 'mistake', 'id': mistake_id}], retest_variant_vectors

    return 'unprobed', [], retest_variant_vectors


def course_comprehension_profile(state: dict, course_id: str, *, language: str = 'zh', instance: Path | str | None = None) -> dict:
    """Compute a pure read-only 4D comprehension granularity profile for one course."""
    lang = resolve_language(state, language)['language']
    course = get(state, 'course', course_id)
    safe_course = _safe_course_dir(course_id)
    instance_path = Path(instance) if instance is not None else None

    activities = {
        aid: data for aid, data in sorted(_rows(state, 'activity'))
        if data.get('course_id') == course_id and not data.get('retired')
    }
    act_versions = _versions(state, 'activity')
    attempt_versions = _versions(state, 'attempt')
    block_versions = _versions(state, 'block')
    cursors = {aid: get(state, 'cursor', aid, False) or {} for aid in activities}

    export_links, all_labs = _discover_export_links(instance_path, course_id, activities)
    variants = {vid: vdata for vid, vdata in sorted(_rows(state, 'variant'))}

    # Index course-scoped thoughts, reflections, method_uses, method_feedbacks
    thoughts = []
    for tid, tdata in sorted(_rows(state, 'thought')):
        anchor = tdata.get('anchor') or {}
        in_scope = (
            tdata.get('course_id') == course_id
            or tdata.get('activity_id') in activities
            or (anchor.get('anchor_kind') == 'course' and anchor.get('anchor_id') == course_id)
            or (anchor.get('anchor_kind') == 'activity' and anchor.get('anchor_id') in activities)
        )
        if in_scope and not tdata.get('reading_id'):
            thoughts.append((tid, tdata))

    reflections = []
    for rid, rdata in sorted(_rows(state, 'reflection')):
        if (rdata.get('course_id') == course_id or rdata.get('activity_id') in activities) and not rdata.get('reading_id'):
            reflections.append((rid, rdata))

    method_uses = {}
    for uid, udata in sorted(_rows(state, 'method_use')):
        if (udata.get('course_id') == course_id or udata.get('activity_id') in activities) and not udata.get('reading_id'):
            method_uses[uid] = udata

    method_feedbacks = []
    for fid, fdata in sorted(_rows(state, 'method_feedback')):
        if (
            fdata.get('course_id') == course_id
            or fdata.get('activity_id') in activities
            or fdata.get('method_use_id') in method_uses
        ) and not fdata.get('reading_id'):
            method_feedbacks.append((fid, fdata))

    feedback_by_episode: dict[tuple, list[tuple[str, dict]]] = {}
    feedback_by_activity: dict[str, list[tuple[str, dict]]] = {}
    for fid, fdata in method_feedbacks:
        aid = fdata.get('activity_id') or method_uses.get(fdata.get('method_use_id'), {}).get('activity_id')
        if aid:
            feedback_by_activity.setdefault(aid, []).append((fid, fdata))
        for ep in fdata.get('episode_refs') or []:
            key_tuple = episode_evidence.episode_key(ep)
            if key_tuple:
                feedback_by_episode.setdefault(key_tuple, []).append((fid, fdata))

    # Build knowledge graph for topology & knowledge_key mapping
    net = knowledge.graph(state, course_id)
    key_episodes: dict[str, list[dict]] = {}

    def register_knowledge_episode(keys: list, evaluated: dict):
        for k in keys:
            if isinstance(k, str) and k:
                key_episodes.setdefault(k, []).append(evaluated)

    nodes: list[dict] = []
    node_by_id: dict[str, dict] = {}
    object_to_node: dict[tuple[str, str], str] = {}
    activity_children_vectors: dict[str, list[dict]] = {aid: [] for aid in activities}
    activity_child_flags: dict[str, dict] = {
        aid: {'indep_correct': False, 'failure': False, 'active_mistake': False}
        for aid in activities
    }
    activity_excerpts: dict[str, list[dict]] = {aid: [] for aid in activities}

    # 1. Process presented / current blocks
    blocks_by_activity: dict[str, list[tuple[str, dict]]] = {aid: [] for aid in activities}
    for bid, bdata in sorted(_rows(state, 'block'), key=lambda row: (block_versions.get(row[0], 0), row[0])):
        aid = bdata.get('activity_id')
        if aid not in activities:
            continue
        cursor_bid = cursors[aid].get('block_id')
        is_presented_or_current = (
            bool(bdata.get('presented_in'))
            or bdata.get('status') in {'presented', 'understood', 'feeling_recorded', 'deferred'}
            or bool(bdata.get('responses'))
            or bool(bdata.get('judgments'))
            or bid == cursor_bid
        )
        if not is_presented_or_current:
            continue
        blocks_by_activity[aid].append((bid, bdata))

    for aid, blist in blocks_by_activity.items():
        for bid, bdata in blist:
            responses = bdata.get('responses') or []
            evals = []
            for resp in responses:
                rid = resp.get('response_id')
                if not rid:
                    continue
                ep = {'kind': 'block', 'id': bid, 'response_id': rid}
                vid = resp.get('variant_id')
                tr = variants.get(vid, {}).get('transformation') if vid else None
                ev = _evaluate_episode(state, ep, transformation=tr, source_role=bdata.get('source_role'))
                evals.append(ev)
                kkeys = knowledge_verification._actual_map(state, ep, ev['basis']) if ev['basis'] else []
                register_knowledge_episode(kkeys, ev)

            if evals:
                # Prefer the standing evaluated response at the gate (last effective, else last)
                effective_evals = [e for e in evals if (e['ep_report'].get('assessment') or {}).get('effective')]
                standing = effective_evals[-1] if effective_evals else evals[-1]
                vec, ev_source = _combine_node_axes([e['vector'] for e in evals], chronological=True)
                verdict = standing['verdict']
                is_indep = standing['independent']
                excerpts = [
                    {'kind': 'block_response', 'id': f'{bid}/{e["episode"]["response_id"]}',
                     'label': f'block/{bid}', 'text': e['answer_text']}
                    for e in evals if e['answer_text']
                ]
                for e in evals:
                    ep_key = episode_evidence.episode_key(e['episode'])
                    for fid, fdata in feedback_by_episode.get(ep_key, []):
                        if fdata.get('observation'):
                            excerpts.append({
                                'kind': 'method_feedback', 'id': fid,
                                'label': f'method_feedback/{fid} ({fdata.get("outcome")})',
                                'text': str(fdata['observation']),
                            })
                        if fdata.get('outcome') == 'contradicted' and vec['refute_specious']['status'] == 'unprobed':
                            vec['refute_specious'] = {
                                'status': 'failed',
                                'evidence_source': 'attributed_saved_record',
                                'evidence_refs': [{'kind': 'method_feedback', 'id': fid}],
                                'detail': 'method_feedback:contradicted',
                            }
                            ev_source = _merge_evidence_source({ev_source, 'attributed_saved_record'})
            else:
                vec, ev_source = _blank_vector(), 'none'
                verdict, is_indep = None, None
                excerpts = []

            node_id = f'block:{bid}'
            node = _finalize_node({
                'id': node_id,
                'node_type': 'block',
                'object_kind': 'block',
                'object_id': bid,
                'activity_id': aid,
                'title': str(bdata.get('teacher_title') or bid),
                'status': str(bdata.get('status') or 'presented'),
                'verdict': verdict,
                'independent': is_indep,
                'evidence_source': ev_source,
                'vector': vec,
                'has_active_mistake': False,
                'prerequisites': [],
                'forks': [],
                'excerpts': excerpts,
                'links': deepcopy(export_links.get(aid, {'teaching_log': None, 'learning_record': None, 'labs': []})),
            })
            nodes.append(node)
            node_by_id[node_id] = node
            object_to_node[('block', bid)] = node_id
            activity_children_vectors[aid].append(vec)
            if verdict == 'correct' and is_indep is True:
                activity_child_flags[aid]['indep_correct'] = True
            if node['has_unclosed_failure']:
                activity_child_flags[aid]['failure'] = True
            activity_excerpts[aid].extend(excerpts[:2])

    # 2. Process exercise problems & attempts
    attempts_by_act_prob: dict[tuple[str, str], list[dict]] = {}
    for att_id, att_data in sorted(_rows(state, 'attempt'), key=lambda row: (row[1].get('submitted_at') or '', attempt_versions.get(row[0], 0), row[0])):
        aid = att_data.get('activity_id')
        if aid not in activities:
            continue
        for ans in att_data.get('answers') or []:
            pid = ans.get('problem_id')
            if isinstance(pid, str) and pid:
                attempts_by_act_prob.setdefault((aid, pid), []).append((att_id, att_data, ans))

    exercises_by_aid = {
        aid: ex_data for aid, ex_data in sorted(_rows(state, 'exercise'))
        if aid in activities or ex_data.get('course_id') == course_id
    }
    problem_pairs: list[tuple[str, str, dict]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for aid, ex_data in sorted(exercises_by_aid.items()):
        probs = ex_data.get('problems') or {}
        ordered_pids = list(dict.fromkeys(list(ex_data.get('teaching_sequence') or []) + list(ex_data.get('source_order') or []) + sorted(probs)))
        for pid in ordered_pids:
            if pid in probs and (aid, pid) not in seen_pairs:
                seen_pairs.add((aid, pid))
                problem_pairs.append((aid, pid, probs[pid]))
    for (aid, pid) in sorted(attempts_by_act_prob):
        if (aid, pid) not in seen_pairs:
            seen_pairs.add((aid, pid))
            problem_pairs.append((aid, pid, {}))

    variant_evals_by_mistake: dict[str, list[dict]] = {}
    problem_node_by_pair: dict[tuple[str, str], str] = {}

    for aid, pid, prob_data in problem_pairs:
        vid = prob_data.get('variant_id')
        variant = variants.get(vid, {}) if vid else {}
        transformation = variant.get('transformation')
        mistake_id = variant.get('mistake_id')
        evals = []
        for att_id, att_data, ans in attempts_by_act_prob.get((aid, pid), []):
            ep = {'kind': 'attempt', 'id': att_id, 'problem_id': pid}
            ev = _evaluate_episode(state, ep, transformation=transformation)
            evals.append(ev)
            kkeys = knowledge_verification._actual_map(state, ep, ev['basis']) if ev['basis'] else []
            if prob_data.get('knowledge_key') and prob_data['knowledge_key'] not in kkeys:
                kkeys.append(prob_data['knowledge_key'])
            register_knowledge_episode(kkeys, ev)

        if evals:
            effective_evals = [e for e in evals if (e['ep_report'].get('assessment') or {}).get('effective')]
            standing = effective_evals[-1] if effective_evals else evals[-1]
            vec, ev_source = _combine_node_axes([e['vector'] for e in evals], chronological=True)
            verdict = standing['verdict']
            is_indep = standing['independent']
            excerpts = []
            if vid and variant.get('body'):
                excerpts.append({
                    'kind': 'variant', 'id': vid,
                    'label': f'variant/{vid} ({transformation or "probe"})',
                    'text': str(variant['body']),
                })
            for e in evals:
                if e['answer_text']:
                    excerpts.append({
                        'kind': 'attempt', 'id': e['episode']['id'],
                        'label': f'attempt/{e["episode"]["id"]}/{pid}',
                        'text': e['answer_text'],
                    })
                ep_key = episode_evidence.episode_key(e['episode'])
                for fid, fdata in feedback_by_episode.get(ep_key, []):
                    if fdata.get('observation'):
                        excerpts.append({
                            'kind': 'method_feedback', 'id': fid,
                            'label': f'method_feedback/{fid} ({fdata.get("outcome")})',
                            'text': str(fdata['observation']),
                        })
                    if fdata.get('outcome') == 'contradicted' and vec['refute_specious']['status'] == 'unprobed':
                        vec['refute_specious'] = {
                            'status': 'failed',
                            'evidence_source': 'attributed_saved_record',
                            'evidence_refs': [{'kind': 'method_feedback', 'id': fid}],
                            'detail': 'method_feedback:contradicted',
                        }
                        ev_source = _merge_evidence_source({ev_source, 'attributed_saved_record'})
        else:
            vec, ev_source = _blank_vector(), 'none'
            verdict, is_indep = None, None
            excerpts = []
            if vid and variant.get('body'):
                excerpts.append({
                    'kind': 'variant', 'id': vid,
                    'label': f'variant/{vid} ({transformation or "probe"})',
                    'text': str(variant['body']),
                })

        if mistake_id:
            for e in evals:
                if (e['ep_report'].get('assessment') or {}).get('effective'):
                    variant_evals_by_mistake.setdefault(mistake_id, []).append(e)

        node_id = f'problem:{aid}::{pid}'
        prob_title = _clip(prob_data.get('text') or f'{pid}', 72)
        if transformation:
            prob_title = f'{pid} [{transformation}]'
        node = _finalize_node({
            'id': node_id,
            'node_type': 'problem',
            'object_kind': 'variant' if vid else 'exercise',
            'object_id': vid or f'{aid}::{pid}',
            'activity_id': aid,
            'problem_id': pid,
            'variant_id': vid,
            'transformation': transformation,
            'mistake_id': mistake_id,
            'title': prob_title,
            'status': str(prob_data.get('status') or ('assessed' if verdict else 'unanswered')),
            'verdict': verdict,
            'independent': is_indep,
            'evidence_source': ev_source,
            'vector': vec,
            'has_active_mistake': bool(mistake_id and (get(state, 'mistake', mistake_id, False) or {}).get('status') in {'active', 'aged'}),
            'prerequisites': [],
            'forks': [f'mistake:{mistake_id}'] if mistake_id else [],
            'excerpts': excerpts,
            'links': deepcopy(export_links.get(aid, {'teaching_log': None, 'learning_record': None, 'labs': []})),
        })
        nodes.append(node)
        node_by_id[node_id] = node
        problem_node_by_pair[(aid, pid)] = node_id
        for att_id, _, _ in attempts_by_act_prob.get((aid, pid), []):
            object_to_node.setdefault(('attempt', att_id), node_id)
        if aid in activity_children_vectors:
            activity_children_vectors[aid].append(vec)
            if verdict == 'correct' and is_indep is True:
                activity_child_flags[aid]['indep_correct'] = True
            if node['has_unclosed_failure']:
                activity_child_flags[aid]['failure'] = True
            activity_excerpts[aid].extend(excerpts[:1])

    # 3. Cross-day independent retention across knowledge keys (non-mistake & mistake support)
    cross_day_verified_keys: dict[str, list[dict]] = {}
    for kkey, ev_list in key_episodes.items():
        indep_correct = [e for e in ev_list if e['verdict'] == 'correct' and e['independent'] is True]
        timed = sorted((e for e in indep_correct if e['instant'] is not None), key=lambda e: e['instant'])
        if len(timed) >= 2 and (timed[-1]['instant'] - timed[0]['instant']).total_seconds() >= 86400:
            cross_day_verified_keys[kkey] = [timed[0], timed[-1]]
            # Mark delayed_retention on the later witness episode node & its parent activity
            later_ep = timed[-1]['episode']
            later_node_id = (
                f'block:{later_ep["id"]}'
                if later_ep.get('kind') == 'block'
                else problem_node_by_pair.get(((timed[-1]['basis'] or {}).get('activity_id'), later_ep.get('problem_id')))
            )
            refs = [episode_evidence._answer_ref(timed[0]['episode']), episode_evidence._answer_ref(later_ep)]
            if later_node_id and later_node_id in node_by_id:
                lnode = node_by_id[later_node_id]
                if lnode['vector']['delayed_retention']['status'] == 'unprobed':
                    lnode['vector']['delayed_retention'] = {
                        'status': 'verified',
                        'evidence_source': 'attributed_saved_record',
                        'evidence_refs': refs,
                        'detail': f'cross_day_retention:{kkey}',
                    }
                    lnode['evidence_source'] = _merge_evidence_source({lnode['evidence_source'], 'attributed_saved_record'})
                    _finalize_node(lnode)
                laid = lnode.get('activity_id')
                if laid in activity_children_vectors:
                    activity_children_vectors[laid].append(lnode['vector'])

    # 4. Process mistakes
    mistakes_summary = []
    for mid, mdata in sorted(_rows(state, 'mistake')):
        if mdata.get('course_id') != course_id:
            continue
        aid = mdata.get('activity_id')
        kkey = mdata.get('knowledge_key') or mid
        ret_status, ret_refs, retest_vecs = _mistake_retest_retention(state, mid, mdata)
        variant_evals = list(variant_evals_by_mistake.get(mid, []))
        # Also include cross-day episodes matching knowledge_key if no explicit mistake retests failed/pending
        k_evals = key_episodes.get(kkey, [])
        if ret_status == 'unprobed' and kkey in cross_day_verified_keys:
            ret_status = 'verified'
            ret_refs = [episode_evidence._answer_ref(e['episode']) for e in cross_day_verified_keys[kkey]]

        vec_items = [e['vector'] for e in sorted(variant_evals, key=lambda x: (x['instant'].isoformat() if x['instant'] else '', str(x['episode'])))]
        if not vec_items and retest_vecs:
            vec_items.extend(retest_vecs)
        vec, ev_source = _combine_node_axes(vec_items, chronological=True)
        if ret_status != 'unprobed':
            vec['delayed_retention'] = {
                'status': ret_status,
                'evidence_source': 'attributed_saved_record' if ret_status in {'verified', 'assisted', 'failed'} else None,
                'evidence_refs': ret_refs,
                'detail': f'mistake_retests:{mdata.get("status")}',
            }
            if ret_status in {'verified', 'assisted', 'failed'}:
                ev_source = _merge_evidence_source({ev_source, 'attributed_saved_record'})

        has_active_mistake = mdata.get('status') in {'active', 'aged'} and ret_status != 'verified'
        excerpts = []
        if mdata.get('root_cause'):
            excerpts.append({'kind': 'mistake', 'id': mid, 'label': f'mistake/{mid}', 'text': str(mdata['root_cause'])})
        for e in variant_evals:
            if e['answer_text']:
                excerpts.append({
                    'kind': 'attempt', 'id': e['episode']['id'],
                    'label': f'variant_answer/{e["episode"]["id"]}',
                    'text': e['answer_text'],
                })

        prereqs = []
        if mdata.get('block_id') and f'block:{mdata["block_id"]}' in node_by_id:
            prereqs.append(f'block:{mdata["block_id"]}')
        elif mdata.get('activity_id') and mdata.get('problem_id') and (mdata['activity_id'], mdata['problem_id']) in problem_node_by_pair:
            prereqs.append(problem_node_by_pair[(mdata['activity_id'], mdata['problem_id'])])

        forks = [
            problem_node_by_pair[(v['activity_id'], v['problem_id'])]
            for vid, v in variants.items()
            if v.get('mistake_id') == mid and (v.get('activity_id'), v.get('problem_id')) in problem_node_by_pair
        ]

        # Verdict/independence summary for danger_cell check
        m_verdict = 'correct' if ret_status == 'verified' else ('incorrect' if ret_status == 'failed' else 'partial')
        m_indep = True if ret_status == 'verified' else (False if ret_status in {'assisted', 'failed'} else None)

        node_id = f'mistake:{mid}'
        node = _finalize_node({
            'id': node_id,
            'node_type': 'mistake',
            'object_kind': 'mistake',
            'object_id': mid,
            'activity_id': aid,
            'knowledge_key': kkey,
            'title': str(kkey),
            'status': str(mdata.get('status') or 'active'),
            'verdict': m_verdict,
            'independent': m_indep,
            'evidence_source': ev_source,
            'vector': vec,
            'has_active_mistake': has_active_mistake,
            'prerequisites': prereqs,
            'forks': forks,
            'excerpts': excerpts,
            'links': deepcopy(export_links.get(aid, {'teaching_log': None, 'learning_record': None, 'labs': []})) if aid else {'teaching_log': None, 'learning_record': None, 'labs': []},
        })
        nodes.append(node)
        node_by_id[node_id] = node
        object_to_node[('mistake', mid)] = node_id
        mistakes_summary.append({
            'id': mid,
            'knowledge_key': kkey,
            'activity_id': aid,
            'status': node['status'],
            'vector': deepcopy(vec),
            'evidence_source': ev_source,
            'danger_cell': node['danger_cell'],
            'unprobed_boundaries': list(node['unprobed_boundaries']),
            'border_style': node['border_style'],
            'retest_count': len(mdata.get('retests') or []),
        })
        if aid in activity_children_vectors:
            activity_children_vectors[aid].append(vec)
            if has_active_mistake:
                activity_child_flags[aid]['active_mistake'] = True
            if node['has_unclosed_failure']:
                activity_child_flags[aid]['failure'] = True

        # If this mistake probed both boundary and refutation across its variants,
        # its constituent variant nodes and origin node are no longer unprobed blind spots.
        if vec['boundary_counterexample']['status'] != 'unprobed' and vec['refute_specious']['status'] != 'unprobed':
            for linked_nid in [*prereqs, *forks]:
                if linked_nid in node_by_id:
                    node_by_id[linked_nid]['danger_cell'] = None
                    node_by_id[linked_nid]['unprobed_boundaries'] = []

    # 5. Process keystones and milestones
    for kid, kdata in sorted(_rows(state, 'keystone')):
        if kdata.get('course_id') != course_id:
            continue
        prereqs = []
        for dep in kdata.get('dependencies') or []:
            dep_kind = dep.get('kind', 'keystone') if isinstance(dep, dict) else 'keystone'
            dep_id = dep.get('id') if isinstance(dep, dict) else dep
            if (dep_kind, dep_id) in object_to_node:
                prereqs.append(object_to_node[(dep_kind, dep_id)])
            elif dep_kind == 'keystone' and isinstance(dep_id, str):
                prereqs.append(f'keystone:{dep_id}')
        excerpts = []
        if kdata.get('claim'):
            excerpts.append({'kind': 'keystone', 'id': kid, 'label': f'keystone/{kid}', 'text': str(kdata['claim'])})
        node_id = f'keystone:{kid}'
        node = _finalize_node({
            'id': node_id,
            'node_type': 'keystone',
            'object_kind': 'keystone',
            'object_id': kid,
            'activity_id': None,
            'title': str(kdata.get('title') or _clip(kdata.get('claim'), 48) or kid),
            'status': str(kdata.get('confirmation_status') or 'draft'),
            'verdict': 'correct' if kdata.get('confirmation_status') == 'student_confirmed' else None,
            'independent': None,
            'evidence_source': 'none',
            'vector': _blank_vector(),
            'has_active_mistake': False,
            'prerequisites': prereqs,
            'forks': [],
            'excerpts': excerpts,
            'links': {'teaching_log': None, 'learning_record': None, 'labs': []},
        })
        nodes.append(node)
        node_by_id[node_id] = node
        object_to_node[('keystone', kid)] = node_id

    for msid, msdata in sorted(_rows(state, 'milestone')):
        if msdata.get('course_id') != course_id or not msdata.get('assessment'):
            continue
        ev = _evaluate_episode(state, {'kind': 'milestone', 'id': msid})
        node_id = f'milestone:{msid}'
        vec = ev['vector']
        node = _finalize_node({
            'id': node_id,
            'node_type': 'milestone',
            'object_kind': 'milestone',
            'object_id': msid,
            'activity_id': None,
            'title': str(msdata.get('milestone_id') or msid),
            'status': str(msdata.get('result') or 'recorded'),
            'verdict': ev['verdict'],
            'independent': ev['independent'],
            'evidence_source': _merge_evidence_source({v['evidence_source'] for v in vec.values()}),
            'vector': vec,
            'has_active_mistake': False,
            'prerequisites': [],
            'forks': [],
            'excerpts': [{'kind': 'milestone', 'id': msid, 'label': f'milestone/{msid}', 'text': str((msdata.get('verification') or {}).get('artifact') or '')}] if (msdata.get('verification') or {}).get('artifact') else [],
            'links': {'teaching_log': None, 'learning_record': None, 'labs': []},
        })
        nodes.append(node)
        node_by_id[node_id] = node
        object_to_node[('milestone', msid)] = node_id

    # 6. Build Activity rollup nodes (ordered logically: lessons/exercises by version & id)
    ordered_activities = sorted(
        activities.items(),
        key=lambda item: (
            0 if item[1].get('activity_type') == 'lesson' else 1,
            act_versions.get(item[0], 0),
            item[0],
        ),
    )
    activities_summary = []
    prev_activity_node = None
    for aid, adata in ordered_activities:
        vec_items = activity_children_vectors.get(aid, [])
        vec, ev_source = _combine_node_axes(vec_items, chronological=False)
        flags = activity_child_flags[aid]
        act_excerpts = list(activity_excerpts[aid])

        for tid, tdata in thoughts:
            if tdata.get('activity_id') == aid and tdata.get('body'):
                act_excerpts.append({'kind': 'thought', 'id': tid, 'label': f'thought/{tid}', 'text': str(tdata['body'])})
        for rid, rdata in reflections:
            if rdata.get('activity_id') == aid and rdata.get('body'):
                act_excerpts.append({'kind': 'reflection', 'id': rid, 'label': f'reflection/{rid}', 'text': str(rdata['body'])})
        for fid, fdata in feedback_by_activity.get(aid, []):
            if fdata.get('observation'):
                act_excerpts.append({
                    'kind': 'method_feedback', 'id': fid,
                    'label': f'method_feedback/{fid} ({fdata.get("outcome")})',
                    'text': str(fdata['observation']),
                })

        node_id = f'activity:{aid}'
        act_links = deepcopy(export_links.get(aid, {'teaching_log': None, 'learning_record': None, 'labs': []}))
        act_verdict = 'correct' if flags['indep_correct'] and not flags['failure'] else ('incorrect' if flags['failure'] else None)
        act_indep = True if flags['indep_correct'] else (False if flags['failure'] else None)
        node = _finalize_node({
            'id': node_id,
            'node_type': 'activity',
            'object_kind': 'activity',
            'object_id': aid,
            'activity_id': aid,
            'activity_type': str(adata.get('activity_type') or 'lesson'),
            'title': str(adata.get('title') or aid),
            'status': str(adata.get('status') or 'ongoing'),
            'verdict': act_verdict,
            'independent': act_indep,
            'evidence_source': ev_source,
            'vector': vec,
            'has_active_mistake': flags['active_mistake'],
            'prerequisites': [prev_activity_node] if prev_activity_node else [],
            'forks': [],
            'excerpts': act_excerpts[:8],
            'links': act_links,
        })
        # Even if an activity has some unrelated failed problem, flag danger_cell if it ALSO has fluent correct unprobed children
        if flags['indep_correct'] and node['unprobed_boundaries'] and node['danger_cell'] is None:
            node['danger_cell'] = DANGER_CELL_CODE

        nodes.append(node)
        node_by_id[node_id] = node
        object_to_node[('activity', aid)] = node_id
        prev_activity_node = node_id
        activities_summary.append({
            'id': aid,
            'title': node['title'],
            'activity_type': node['activity_type'],
            'status': node['status'],
            'vector': deepcopy(vec),
            'evidence_source': ev_source,
            'danger_cell': node['danger_cell'],
            'unprobed_boundaries': list(node['unprobed_boundaries']),
            'border_style': node['border_style'],
            'links': act_links,
        })

    # Attach course-level thoughts/reflections that didn't bind to a specific activity onto the first activity if present
    if ordered_activities:
        first_act_node = node_by_id[f'activity:{ordered_activities[0][0]}']
        for tid, tdata in thoughts:
            if not tdata.get('activity_id') and tdata.get('body'):
                first_act_node['excerpts'].append({'kind': 'thought', 'id': tid, 'label': f'thought/{tid}', 'text': str(tdata['body'])})
        for rid, rdata in reflections:
            if not rdata.get('activity_id') and rdata.get('body'):
                first_act_node['excerpts'].append({'kind': 'reflection', 'id': rid, 'label': f'reflection/{rid}', 'text': str(rdata['body'])})

    # 7. Build topology edges
    edges = []
    seen_edges = set()

    def add_edge(src: str, dst: str, kind: str):
        if src == dst or src not in node_by_id or dst not in node_by_id:
            return
        sig = (src, dst, kind)
        if sig in seen_edges:
            return
        seen_edges.add(sig)
        solid = node_by_id[src]['border_style'] == 'solid' and node_by_id[dst]['border_style'] == 'solid'
        edges.append({'from': src, 'to': dst, 'kind': kind, 'style': 'solid' if solid else 'dashed'})

    for i in range(len(ordered_activities) - 1):
        add_edge(f'activity:{ordered_activities[i][0]}', f'activity:{ordered_activities[i + 1][0]}', 'sequence')

    for node in nodes:
        if node['node_type'] in {'block', 'problem'} and node.get('activity_id'):
            add_edge(f'activity:{node["activity_id"]}', node['id'], 'contains')
        if node['node_type'] == 'mistake':
            if node['prerequisites']:
                for pre in node['prerequisites']:
                    add_edge(pre, node['id'], 'origin')
            elif node.get('activity_id'):
                add_edge(f'activity:{node["activity_id"]}', node['id'], 'origin')
        if node['node_type'] == 'problem' and node.get('mistake_id'):
            m_node_id = f'mistake:{node["mistake_id"]}'
            if m_node_id in node_by_id:
                add_edge(m_node_id, node['id'], 'variant')
        if node['node_type'] == 'keystone':
            for pre in node['prerequisites']:
                add_edge(pre, node['id'], 'prereq')

    for edge in net.get('edges', []):
        src = object_to_node.get(edge['a'])
        dst = object_to_node.get(edge['b'])
        if src and dst:
            add_edge(src, dst, 'knowledge')
            if dst not in node_by_id[src]['forks'] and edge['source'] in {'link', 'reference'}:
                node_by_id[src]['forks'].append(dst)

    # 8. Course-level 4-axis summary (explicitly NEVER collapsed into a single score!)
    leaf_nodes = [n for n in nodes if n['node_type'] != 'activity']
    eval_nodes = leaf_nodes if leaf_nodes else nodes
    axes_summary = {}
    for axis in GRANULARITY_AXES:
        counts = {s: 0 for s in ('verified', 'assisted', 'failed', 'pending', 'unprobed')}
        ev_sources = set()
        for node in eval_nodes:
            st = node['vector'][axis]['status']
            counts[st] = counts.get(st, 0) + 1
            if node['vector'][axis].get('evidence_source'):
                ev_sources.add(node['vector'][axis]['evidence_source'])
        rolled = _rollup_status([n['vector'][axis]['status'] for n in eval_nodes])
        axes_summary[axis] = {
            'key': axis,
            'label': _AXIS_LABELS[axis][lang],
            'status': rolled,
            'counts': counts,
            'evidence_sources': sorted(ev_sources),
        }

    danger_nodes = [
        {
            'id': n['id'],
            'node_type': n['node_type'],
            'title': n['title'],
            'danger_cell': n['danger_cell'],
            'unprobed_boundaries': list(n['unprobed_boundaries']),
        }
        for n in eval_nodes
        if n.get('danger_cell') == DANGER_CELL_CODE
    ]

    atlas_rel = f'exports/{safe_course}/comprehension_atlas.html'
    atlas_exists = bool(instance_path and (instance_path / atlas_rel).is_file())

    return {
        'schema_version': 1,
        'course_id': course_id,
        'course_title': str(course.get('title') or course_id),
        'course_type': str(course.get('course_type') or 'mastery'),
        'language': lang,
        'revision': state.get('revision', 0),
        'read_only': True,
        'collapsed_score_omitted': True,
        'axes': axes_summary,
        'activities': activities_summary,
        'mistakes': mistakes_summary,
        'nodes': nodes,
        'edges': edges,
        'danger_cells': danger_nodes,
        'danger_cell_count': len(danger_nodes),
        'thoughts_count': len(thoughts),
        'reflections_count': len(reflections),
        'method_uses_count': len(method_uses),
        'method_feedbacks_count': len(method_feedbacks),
        'labs': all_labs,
        'atlas_relative_path': atlas_rel,
        'atlas_exists': atlas_exists,
    }


def _md_cell(value: str) -> str:
    return (
        str(value if value is not None else '')
        .replace('&', '&amp;')
        .replace('<', '&lt;')
        .replace('>', '&gt;')
        .replace('|', '&#124;')
        .replace('\r', '')
        .replace('\n', ' ')
    )


def render_comprehension_section(profile: dict, *, language: str = 'zh') -> str:
    """Render a concise 4D vector summary table for embedding in a course README.md."""
    lang = resolve_language(None, language if language is not None else profile.get('language', 'zh'))['language']
    zh = lang == 'zh'
    lines = []
    if zh:
        lines.append('## 四维理解细度标尺')
        lines.append('')
        lines.append('四维向量独立呈示、绝不折叠为单一总分；仅无提示独立实证（`independent`）计为已核实。')
        lines.append('')
        lines.append('图例：`✓ 独立实证` · `◐ 有助完成` · `✗ 错解/未过` · `◷ 复测中` · `○ 未探测`')
        lines.append('')
        lines.append('| 活动 / 知识点 | 前提拆解 | 边界与反例 | 辨伪抗干扰 | 跨期独立保持 | 未探测盲区 |')
    else:
        lines.append('## 4D Comprehension Granularity Ruler')
        lines.append('')
        lines.append('Four independent axes (never collapsed into a single score); only unassisted independent evidence counts as verified.')
        lines.append('')
        lines.append('Legend: `✓ Verified` · `◐ Assisted` · `✗ Failed` · `◷ Pending` · `○ Unprobed`')
        lines.append('')
        lines.append('| Activity / Knowledge Point | Premise Unpacking | Boundary & Counterexample | Refuting Specious Claims | Delayed Retention | Unprobed Blind Spots |')
    lines.append('|---|---|---|---|---|---|')

    rows = []
    for act in profile.get('activities', []):
        kind_tag = act.get('activity_type', 'activity')
        rows.append((f'{act["title"]} (`{kind_tag}`)', act['vector'], act.get('danger_cell'), act.get('unprobed_boundaries', [])))
    for m in profile.get('mistakes', []):
        rows.append((f'{m["knowledge_key"]} (`{m["id"]}`)', m['vector'], m.get('danger_cell'), m.get('unprobed_boundaries', [])))
    if not rows:
        for node in profile.get('nodes', []):
            rows.append((f'{node["title"]} (`{node["node_type"]}`)', node['vector'], node.get('danger_cell'), node.get('unprobed_boundaries', [])))

    if not rows:
        empty_row = (
            '| ' + ('暂无活动或知识点实证' if zh else 'No activities or knowledge points yet')
            + ' | ○ 未探测 | ○ 未探测 | ○ 未探测 | ○ 未探测 | 0 |'
            if zh else
            '| No activities or knowledge points yet | ○ Unprobed | ○ Unprobed | ○ Unprobed | ○ Unprobed | 0 |'
        )
        lines.append(empty_row)
    else:
        for label, vec, danger_cell, unprobed in rows:
            cells = [_STATUS_LABELS[vec[ax]['status']][lang] for ax in GRANULARITY_AXES]
            if danger_cell:
                miss_names = ', '.join(_AXIS_SHORT[ax][lang] for ax in unprobed)
                blind_cell = (f'⚠ {len(unprobed)} ({miss_names})' if zh else f'⚠ {len(unprobed)} ({miss_names})')
            elif unprobed:
                blind_cell = str(len(unprobed))
            else:
                blind_cell = '0'
            lines.append(f'| {_md_cell(label)} | {" | ".join(cells)} | {_md_cell(blind_cell)} |')

    lines.append('')
    danger_count = int(profile.get('danger_cell_count', 0))
    atlas_rel = profile.get('atlas_relative_path', 'exports/comprehension_atlas.html')
    if zh:
        lines.append(f'- **「学生精熟 × 模型数据薄」盲区告警数**：{danger_count}（已判正确且独立，但边界或辨伪尚未探测）')
        if profile.get('atlas_exists'):
            lines.append(f'- **交互式双栏图谱 (Fold Atlas)**：[{atlas_rel}](../../{atlas_rel})')
        else:
            lines.append(f'- **交互式双栏图谱 (Fold Atlas)**：`{atlas_rel}`')
    else:
        lines.append(f'- **Fluent-terse unprobed-boundary alerts**: {danger_count} (correct and independent, yet boundary or refutation remains unprobed)')
        if profile.get('atlas_exists'):
            lines.append(f'- **Interactive Fold Atlas**: [{atlas_rel}](../../{atlas_rel})')
        else:
            lines.append(f'- **Interactive Fold Atlas**: `{atlas_rel}`')
    lines.append('')
    return '\n'.join(lines)


def _script_json(value) -> str:
    return (
        json.dumps(value, ensure_ascii=False)
        .replace('&', '\\u0026')
        .replace('<', '\\u003c')
        .replace('>', '\\u003e')
        .replace('\u2028', '\\u2028')
        .replace('\u2029', '\\u2029')
    )


def _layout_svg(profile: dict, lang: str) -> tuple[str, int, int]:
    """Build deterministic, self-contained inline SVG markup (zero http:// or xmlns URIs)."""
    nodes = profile.get('nodes', [])
    edges = profile.get('edges', [])
    copy = _UI_COPY[lang]
    if not nodes:
        empty_svg = (
            f'<svg id="atlas-svg" viewBox="0 0 640 160" role="img" aria-label="{html.escape(copy["left_heading"])}">'
            f'<text x="32" y="84" fill="#64748b" font-size="14">{html.escape(copy["empty_nodes"])}</text></svg>'
        )
        return empty_svg, 640, 160

    node_w, node_h = 224, 78
    col_gap, row_gap = 46, 28
    pad_x, pad_y = 26, 26

    # Group into activity columns plus one column for course-level keystones/milestones/unattached
    columns: list[list[dict]] = []
    act_cols: dict[str, list[dict]] = {}
    for act in profile.get('activities', []):
        aid = act['id']
        col = []
        act_node = next((n for n in nodes if n['id'] == f'activity:{aid}'), None)
        if act_node:
            col.append(act_node)
        for n in nodes:
            if n['node_type'] != 'activity' and n.get('activity_id') == aid:
                col.append(n)
        if col:
            act_cols[aid] = col
            columns.append(col)

    misc = [n for n in nodes if n['node_type'] != 'activity' and n.get('activity_id') not in act_cols]
    if misc:
        columns.append(misc)
    if not columns:
        columns.append(nodes)

    positions: dict[str, tuple[int, int]] = {}
    max_rows = 1
    for col_idx, col_nodes in enumerate(columns):
        max_rows = max(max_rows, len(col_nodes))
        x = pad_x + col_idx * (node_w + col_gap)
        for row_idx, node in enumerate(col_nodes):
            y = pad_y + row_idx * (node_h + row_gap)
            positions[node['id']] = (x, y)

    width = max(680, pad_x * 2 + len(columns) * node_w + max(0, len(columns) - 1) * col_gap)
    height = max(320, pad_y * 2 + max_rows * node_h + max(0, max_rows - 1) * row_gap)

    parts = [f'<svg id="atlas-svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="{html.escape(copy["left_heading"])}">']
    parts.append('<defs><marker id="arrow-solid" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#1f6f5b"/></marker><marker id="arrow-dashed" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#94a3b8"/></marker></defs>')

    # Draw edges first
    for edge in edges:
        if edge['from'] not in positions or edge['to'] not in positions:
            continue
        x1, y1 = positions[edge['from']]
        x2, y2 = positions[edge['to']]
        if edge['kind'] == 'sequence':
            sx, sy = x1 + node_w, y1 + node_h // 2
            ex, ey = x2, y2 + node_h // 2
            mx = (sx + ex) // 2
            d = f'M {sx} {sy} C {mx} {sy}, {mx} {ey}, {ex} {ey}'
        elif x1 == x2:
            sx, sy = x1 + 22, y1 + node_h
            ex, ey = x2 + 22, y2
            d = f'M {sx} {sy} L {ex} {ey}'
        else:
            sx, sy = x1 + node_w // 2, y1 + node_h // 2
            ex, ey = x2 + node_w // 2, y2 + node_h // 2
            cx, cy = (sx + ex) // 2, min(sy, ey) - 24
            d = f'M {sx} {sy} Q {cx} {cy} {ex} {ey}'

        solid = edge['style'] == 'solid'
        stroke = '#1f6f5b' if solid else '#94a3b8'
        dash = '' if solid else ' stroke-dasharray="6,4"'
        marker = 'url(#arrow-solid)' if solid else 'url(#arrow-dashed)'
        parts.append(
            f'<path class="atlas-edge {edge["style"]}" data-from="{html.escape(edge["from"])}" '
            f'data-to="{html.escape(edge["to"])}" d="{d}" fill="none" stroke="{stroke}" '
            f'stroke-width="1.8"{dash} marker-end="{marker}"/>'
        )

    status_colors = {
        'verified': '#15803d',
        'assisted': '#d97706',
        'failed': '#dc2626',
        'pending': '#2563eb',
        'unprobed': '#cbd5e1',
    }

    for node in nodes:
        x, y = positions[node['id']]
        solid = node['border_style'] == 'solid'
        has_fail = node['has_unclosed_failure']
        has_danger = bool(node.get('danger_cell'))
        if has_fail:
            fill, stroke = '#fef2f2', '#b91c1c'
        elif has_danger:
            fill, stroke = '#fff7ed', '#c2410c'
        elif solid:
            fill, stroke = '#f0fdf4', '#1f6f5b'
        else:
            fill, stroke = '#f8fafc', '#64748b'
        dash = '' if solid else ' stroke-dasharray="6,4"'
        classes = f'atlas-node {node["border_style"]}' + (' danger' if has_danger else '')
        type_lbl = copy['node_type_labels'].get(node['node_type'], node['node_type'])
        badge_parts = []
        if has_danger:
            badge_parts.append(copy['badge_danger'])
        if node.get('prerequisites'):
            badge_parts.append(copy['badge_prereq'])
        if node.get('forks'):
            badge_parts.append(copy['badge_fork'])
        badge_str = ' '.join(badge_parts[:2])

        parts.append(
            f'<g class="{classes}" data-node-id="{html.escape(node["id"])}" '
            f'data-node-type="{html.escape(node["node_type"])}" '
            f'data-danger="{1 if has_danger else 0}" tabindex="0" role="button" '
            f'aria-label="{html.escape(node["title"])}">'
        )
        parts.append(
            f'<rect x="{x}" y="{y}" width="{node_w}" height="{node_h}" rx="10" ry="10" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2"{dash}/>'
        )
        parts.append(
            f'<text x="{x + 10}" y="{y + 18}" font-size="11" fill="#475569" font-weight="600">{html.escape(type_lbl)}</text>'
        )
        if badge_str:
            parts.append(
                f'<text x="{x + node_w - 10}" y="{y + 18}" text-anchor="end" font-size="10.5" '
                f'fill="{stroke}" font-weight="700">{html.escape(badge_str)}</text>'
            )
        parts.append(
            f'<text x="{x + 10}" y="{y + 39}" font-size="13" fill="#0f172a" font-weight="700">'
            f'{html.escape(_clip(node["title"], 22))}</text>'
        )
        # Render 4 mini axis bars inside the SVG node (never one single score bar!)
        bar_w = (node_w - 20 - 12) // 4
        for idx, ax in enumerate(GRANULARITY_AXES):
            st = node['vector'][ax]['status']
            bx = x + 10 + idx * (bar_w + 4)
            by = y + 54
            parts.append(
                f'<rect x="{bx}" y="{by}" width="{bar_w}" height="10" rx="3" fill="{status_colors[st]}"/>'
            )
            parts.append(
                f'<title>{html.escape(node["title"])} - {html.escape(_AXIS_LABELS[ax][lang])}: {html.escape(st)}</title>'
            )
        parts.append('</g>')

    parts.append('</svg>')
    return '\n'.join(parts), width, height


def render_comprehension_atlas_html(profile: dict) -> str:
    """Render a self-contained dual-pane Fold Atlas offline HTML document (zero external URLs)."""
    lang = profile['language']
    copy = _UI_COPY[lang]
    svg_markup, _, _ = _layout_svg(profile, lang)

    axis_pills = []
    for ax in GRANULARITY_AXES:
        info = profile['axes'][ax]
        st = info['status']
        axis_pills.append(
            f'<span class="axis-pill status-{st}">'
            f'{html.escape(_AXIS_LABELS[ax][lang])}: '
            f'{html.escape(_STATUS_LABELS[st][lang])} '
            f'({info["counts"]["verified"]})</span>'
        )

    payload = {
        'course_id': profile['course_id'],
        'course_title': profile['course_title'],
        'language': lang,
        'axes': GRANULARITY_AXES,
        'axis_labels': {ax: _AXIS_LABELS[ax][lang] for ax in GRANULARITY_AXES},
        'nodes': profile['nodes'],
        'labs': profile.get('labs', []),
        'danger_cell_count': profile['danger_cell_count'],
        'ui': copy,
    }

    return f'''<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(profile["course_title"])} - {html.escape(copy["page_title"])}</title>
<style>
*{{box-sizing:border-box}}
body{{margin:0;font:15px/1.6 system-ui,-apple-system,sans-serif;background:#f4f6f8;color:#0f172a}}
header{{padding:1rem 1.5rem;background:#ffffff;border-bottom:1px solid #dbe2ea}}
h1{{margin:0 0 .25rem;font-size:1.35rem;color:#12344d}}
.sub{{margin:0 0 .75rem;color:#475569;font-size:.92rem}}
.pills{{display:flex;flex-wrap:wrap;gap:.5rem;margin-bottom:.75rem}}
.axis-pill{{padding:.25rem .65rem;border-radius:999px;font-size:.82rem;font-weight:600;border:1px solid #cbd5e1;background:#f8fafc}}
.status-verified{{background:#ecfdf5;border-color:#86efac;color:#166534}}
.status-assisted{{background:#fffbeb;border-color:#fcd34d;color:#92400e}}
.status-failed{{background:#fef2f2;border-color:#fca5a5;color:#991b1b}}
.status-pending{{background:#eff6ff;border-color:#93c5fd;color:#1e40af}}
.status-unprobed{{background:#f8fafc;border-color:#cbd5e1;color:#475569}}
.toolbar{{display:flex;flex-wrap:wrap;gap:.75rem;align-items:center;justify-content:space-between}}
.filters{{display:flex;flex-wrap:wrap;gap:.4rem}}
.filter-btn{{cursor:pointer;padding:.3rem .75rem;border-radius:6px;border:1px solid #cbd5e1;background:#fff;font:inherit;font-size:.85rem}}
.filter-btn.active{{background:#12344d;color:#fff;border-color:#12344d}}
.legend{{display:flex;flex-wrap:wrap;gap:.9rem;font-size:.82rem;color:#475569}}
.atlas-grid{{display:grid;grid-template-columns:minmax(360px,1.25fr) minmax(320px,1fr);gap:1rem;padding:1rem 1.5rem;align-items:start}}
@media(max-width:960px){{.atlas-grid{{grid-template-columns:1fr}}}}
.pane{{background:#fff;border:1px solid #dbe2ea;border-radius:10px;padding:1rem 1.15rem;box-shadow:0 1px 2px rgba(15,23,42,.04)}}
.pane h2{{margin:0 0 .75rem;font-size:1.05rem;color:#12344d;border-bottom:1px solid #edf2f7;padding-bottom:.45rem}}
.svg-wrap{{overflow:auto;max-height:76vh;border:1px solid #e2e8f0;border-radius:8px;background:#fcfdff}}
.atlas-node{{cursor:pointer}}
.atlas-node.is-hidden{{opacity:.16}}
.atlas-node.is-selected rect:first-of-type{{stroke-width:3.5;filter:drop-shadow(0 0 4px rgba(18,52,77,.35))}}
.vec-row{{margin-bottom:.7rem;padding:.55rem .7rem;border:1px solid #e2e8f0;border-radius:8px;background:#fafbfc}}
.vec-head{{display:flex;justify-content:space-between;align-items:center;gap:.5rem;font-weight:600;font-size:.9rem}}
.vec-bar-track{{height:9px;border-radius:999px;background:#e2e8f0;margin:.4rem 0 .25rem;overflow:hidden}}
.vec-bar-fill{{height:100%;border-radius:999px}}
.fill-verified{{width:100%;background:#16a34a}}
.fill-assisted{{width:66%;background:#d97706}}
.fill-failed{{width:100%;background:#dc2626}}
.fill-pending{{width:45%;background:#2563eb}}
.fill-unprobed{{width:8%;background:#94a3b8}}
.vec-meta{{font-size:.78rem;color:#475569}}
.danger-box{{padding:.7rem .85rem;margin:.75rem 0;border-radius:8px;background:#fff7ed;border:1px solid #fdba74;color:#9a3412}}
.excerpt{{margin:.5rem 0;padding:.55rem .7rem;border-left:3px solid #327b9a;background:#f8fafc;border-radius:4px}}
.excerpt-label{{font-size:.78rem;font-weight:600;color:#334155;margin-bottom:.2rem}}
.excerpt pre{{margin:0;white-space:pre-wrap;font:13px/1.5 Consolas,monospace;color:#0f172a}}
.chip-list{{display:flex;flex-wrap:wrap;gap:.4rem;margin:.35rem 0 .75rem}}
.chip-btn{{cursor:pointer;padding:.2rem .55rem;border-radius:999px;border:1px solid #cbd5e1;background:#f8fafc;font:inherit;font-size:.8rem;color:#1e3a5f}}
.link-list{{display:flex;flex-direction:column;gap:.35rem}}
.link-list a{{color:#155e75;text-decoration:none;font-weight:600}}
.link-list a:hover{{text-decoration:underline}}
.meta-row{{display:flex;flex-wrap:wrap;gap:.5rem;margin-bottom:.75rem;font-size:.84rem}}
.meta-badge{{padding:.18rem .5rem;border-radius:5px;background:#eef2f6;color:#334155}}
.muted{{color:#64748b}}
</style>
</head>
<body>
<header>
  <h1>{html.escape(profile["course_title"])} · {html.escape(copy["page_title"])}</h1>
  <p class="sub">{html.escape(copy["subtitle"])}</p>
  <div class="pills">{"".join(axis_pills)}</div>
  <div class="toolbar">
    <div class="filters" role="group">
      <button type="button" class="filter-btn active" data-filter="all">{html.escape(copy["filter_all"])}</button>
      <button type="button" class="filter-btn" data-filter="danger">{html.escape(copy["filter_danger"])} ({profile["danger_cell_count"]})</button>
      <button type="button" class="filter-btn" data-filter="activity">{html.escape(copy["filter_activity"])}</button>
      <button type="button" class="filter-btn" data-filter="mistake">{html.escape(copy["filter_mistake"])}</button>
    </div>
    <div class="legend">
      <span>▬ {html.escape(copy["legend_solid"])}</span>
      <span>┄ {html.escape(copy["legend_dashed"])}</span>
      <span>! {html.escape(copy["legend_danger"])}</span>
    </div>
  </div>
</header>
<main class="atlas-grid">
  <section class="pane" aria-labelledby="left-title">
    <h2 id="left-title">{html.escape(copy["left_heading"])}</h2>
    <div class="svg-wrap">{svg_markup}</div>
  </section>
  <section class="pane" aria-labelledby="right-title">
    <h2 id="right-title">{html.escape(copy["right_heading"])}</h2>
    <div id="inspector"><p class="muted">{html.escape(copy["select_prompt"])}</p></div>
  </section>
</main>
<script id="atlas-data" type="application/json">{_script_json(payload)}</script>
<script>
(function(){{
  const DATA = JSON.parse(document.getElementById('atlas-data').textContent);
  const UI = DATA.ui;
  const byId = Object.create(null);
  for (const n of DATA.nodes) {{ byId[n.id] = n; }}
  const inspector = document.getElementById('inspector');
  const svgNodes = Array.from(document.querySelectorAll('.atlas-node'));

  function el(tag, cls, text) {{
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }}

  function renderInspector(nodeId) {{
    const n = byId[nodeId];
    if (!n) return;
    for (const g of svgNodes) {{
      g.classList.toggle('is-selected', g.getAttribute('data-node-id') === nodeId);
    }}
    inspector.replaceChildren();
    const title = el('h3', null, n.title);
    title.style.margin = '0 0 .45rem';
    inspector.appendChild(title);

    const meta = el('div', 'meta-row');
    meta.appendChild(el('span', 'meta-badge', (UI.node_type_labels[n.node_type] || n.node_type) + ' · ' + n.object_id));
    const vText = n.verdict ? (UI.verdict_names[n.verdict] || n.verdict) : UI.no_verdict;
    meta.appendChild(el('span', 'meta-badge', UI.verdict_label + ': ' + vText));
    const indText = n.independent === true ? UI.indep_true : (n.independent === false ? UI.indep_false : UI.indep_unknown);
    meta.appendChild(el('span', 'meta-badge', UI.independence_label + ': ' + indText));
    meta.appendChild(el('span', 'meta-badge', UI.source_label + ': ' + (UI.source_names[n.evidence_source] || n.evidence_source)));
    inspector.appendChild(meta);

    if (n.danger_cell) {{
      const box = el('div', 'danger-box');
      box.appendChild(el('strong', null, UI.danger_title + ' (' + n.danger_cell + ')'));
      const missing = (n.unprobed_boundaries || []).map(ax => DATA.axis_labels[ax] || ax).join(', ');
      box.appendChild(el('p', null, UI.danger_body + ' ' + missing));
      inspector.appendChild(box);
    }}

    inspector.appendChild(el('h4', null, UI.axes_heading));
    for (const ax of DATA.axes) {{
      const item = n.vector[ax];
      const row = el('div', 'vec-row');
      const head = el('div', 'vec-head');
      head.appendChild(el('span', null, DATA.axis_labels[ax] || ax));
      head.appendChild(el('span', 'axis-pill status-' + item.status, UI.status_names[item.status] || item.status));
      row.appendChild(head);
      const track = el('div', 'vec-bar-track');
      track.appendChild(el('div', 'vec-bar-fill fill-' + item.status));
      row.appendChild(track);
      const detailParts = [];
      if (item.evidence_source) detailParts.push(UI.source_names[item.evidence_source] || item.evidence_source);
      if (item.detail) detailParts.push(item.detail);
      if (detailParts.length) row.appendChild(el('div', 'vec-meta', detailParts.join(' · ')));
      inspector.appendChild(row);
    }}

    const relHeading = el('h4', null, UI.prereq_heading);
    inspector.appendChild(relHeading);
    const chips = el('div', 'chip-list');
    const addChips = (arr, prefix) => {{
      for (const tid of arr || []) {{
        if (!byId[tid]) continue;
        const btn = el('button', 'chip-btn', prefix + ': ' + byId[tid].title);
        btn.type = 'button';
        btn.addEventListener('click', () => renderInspector(tid));
        chips.appendChild(btn);
      }}
    }};
    addChips(n.prerequisites, UI.prereq_label);
    addChips(n.forks, UI.fork_label);
    if (!chips.childNodes.length) chips.appendChild(el('span', 'muted', UI.none_label));
    inspector.appendChild(chips);

    inspector.appendChild(el('h4', null, UI.excerpts_heading));
    if (n.excerpts && n.excerpts.length) {{
      for (const ex of n.excerpts) {{
        const card = el('div', 'excerpt');
        card.appendChild(el('div', 'excerpt-label', ex.label || ex.kind));
        card.appendChild(el('pre', null, ex.text));
        inspector.appendChild(card);
      }}
    }} else {{
      inspector.appendChild(el('p', 'muted', UI.none_label));
    }}

    const links = n.links || {{}};
    const linkItems = [];
    const seenHref = new Set();
    if (links.teaching_log) {{ seenHref.add(links.teaching_log); linkItems.push([UI.link_teaching, links.teaching_log]); }}
    if (links.learning_record) {{ seenHref.add(links.learning_record); linkItems.push([UI.link_record, links.learning_record]); }}
    for (const lab of [...(links.labs || []), ...(DATA.labs || [])]) {{
      if (!lab || !lab.path || seenHref.has(lab.path)) continue;
      seenHref.add(lab.path);
      linkItems.push([UI.link_lab_prefix + (lab.slug || lab.path), lab.path]);
    }}
    if (linkItems.length) {{
      inspector.appendChild(el('h4', null, UI.links_heading));
      const list = el('div', 'link-list');
      for (const [label, href] of linkItems) {{
        const a = el('a', null, label);
        a.setAttribute('href', href);
        list.appendChild(a);
      }}
      inspector.appendChild(list);
    }}
  }}

  for (const g of svgNodes) {{
    const nid = g.getAttribute('data-node-id');
    g.addEventListener('click', () => renderInspector(nid));
    g.addEventListener('keydown', evt => {{
      if (evt.key === 'Enter' || evt.key === ' ') {{
        evt.preventDefault();
        renderInspector(nid);
      }}
    }});
  }}

  for (const btn of document.querySelectorAll('.filter-btn')) {{
    btn.addEventListener('click', () => {{
      const mode = btn.getAttribute('data-filter');
      for (const b of document.querySelectorAll('.filter-btn')) {{
        b.classList.toggle('active', b === btn);
      }}
      for (const g of svgNodes) {{
        const show = (
          mode === 'all' ||
          (mode === 'danger' && g.getAttribute('data-danger') === '1') ||
          (mode === 'activity' && g.getAttribute('data-node-type') === 'activity') ||
          (mode === 'mistake' && g.getAttribute('data-node-type') === 'mistake')
        );
        g.classList.toggle('is-hidden', !show);
      }}
    }});
  }}

  if (DATA.nodes.length) {{
    const initial = DATA.nodes.find(n => n.danger_cell) || DATA.nodes.find(n => n.node_type === 'activity') || DATA.nodes[0];
    renderInspector(initial.id);
  }} else if (DATA.labs && DATA.labs.length) {{
    inspector.appendChild(el('h4', null, UI.links_heading));
    const list = el('div', 'link-list');
    for (const lab of DATA.labs) {{
      if (!lab || !lab.path) continue;
      const a = el('a', null, UI.link_lab_prefix + (lab.slug || lab.path));
      a.setAttribute('href', lab.path);
      list.appendChild(a);
    }}
    inspector.appendChild(list);
  }}
}})();
</script>
</body>
</html>
'''


def _atomic_write_text(store: Journal, target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    _safe_target(target)
    fd, temporary = tempfile.mkstemp(prefix='.atlas-', dir=target.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        _safe_target(target)
        os.replace(temporary, target)
        store._directory_sync(target.parent)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _check_atlas_conflict(atlas_path: Path, manifest_path: Path, course_id: str, overwrite: bool) -> dict | None:
    _safe_target(atlas_path)
    _safe_target(manifest_path)
    if overwrite:
        return None
    if atlas_path.exists() and not manifest_path.exists():
        raise DomainError(
            'ATLAS_EXPORT_CONFLICT',
            'An unmanaged comprehension_atlas.html already exists; pass overwrite=True to replace it.',
            {'path': str(atlas_path)},
        )
    if manifest_path.exists():
        if not manifest_path.is_file():
            raise DomainError('ATLAS_EXPORT_CONFLICT', 'Invalid atlas manifest file.', {'path': str(manifest_path)})
        try:
            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            raise DomainError('ATLAS_EXPORT_CONFLICT', 'Cannot read .atlas-manifest.json; pass overwrite=True to rebuild.', {'path': str(manifest_path)}) from exc
        if (
            not isinstance(manifest, dict)
            or manifest.get('schema') != ATLAS_MANIFEST_SCHEMA
            or manifest.get('course_id') != course_id
            or not isinstance(manifest.get('html_sha256'), str)
        ):
            raise DomainError('ATLAS_EXPORT_CONFLICT', 'Atlas manifest mismatch; pass overwrite=True to rebuild.', {'path': str(manifest_path)})
        if not atlas_path.is_file() or _sha256(atlas_path.read_bytes()) != manifest['html_sha256']:
            raise DomainError(
                'ATLAS_EXPORT_CONFLICT',
                'Existing comprehension_atlas.html was manually modified; pass overwrite=True to replace it.',
                {'path': str(atlas_path)},
            )
        return manifest
    return None


def export_comprehension_atlas(instance, course_id: str, *, language: str | None = None, overwrite: bool = False) -> dict:
    """Export self-contained dual-pane Fold Atlas HTML + .atlas-manifest.json."""
    store = Journal(instance)
    with store._lock():
        state = store._read_locked()[0]
        lang = resolve_language(state, language)['language']
        profile = course_comprehension_profile(state, course_id, language=lang, instance=store.root)
        safe_course = _safe_course_dir(course_id)
        atlas_dir = store.root / 'exports' / safe_course
        atlas_path = atlas_dir / 'comprehension_atlas.html'
        manifest_path = atlas_dir / '.atlas-manifest.json'

        prior_manifest = _check_atlas_conflict(atlas_path, manifest_path, course_id, overwrite)
        html_text = render_comprehension_atlas_html(profile)
        html_sha = _sha256(html_text.encode('utf-8'))
        unchanged = bool(
            prior_manifest
            and prior_manifest.get('html_sha256') == html_sha
            and prior_manifest.get('language') == lang
            and atlas_path.is_file()
        )
        if not unchanged:
            manifest_payload = json.dumps(
                {
                    'schema': ATLAS_MANIFEST_SCHEMA,
                    'course_id': course_id,
                    'language': lang,
                    'revision': state.get('revision', 0),
                    'html_file': 'comprehension_atlas.html',
                    'html_sha256': html_sha,
                    'profile_sha256': digest(profile),
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            ) + '\n'
            _atomic_write_text(store, atlas_path, html_text)
            _atomic_write_text(store, manifest_path, manifest_payload)

        return {
            'ok': True,
            'course_id': course_id,
            'language': lang,
            'path': str(atlas_path),
            'relative_path': f'exports/{safe_course}/comprehension_atlas.html',
            'manifest_path': str(manifest_path),
            'html_sha256': html_sha,
            'updated': not unchanged,
            'revision': state.get('revision', 0),
            'node_count': len(profile['nodes']),
            'danger_cell_count': profile['danger_cell_count'],
            'read_only': True,
            'saved_facts_changed': False,
        }
