"""Human-readable evidence dimensions, kept out of teaching prose."""
from t2ag_next.domains.course.episode_evidence import read_episode


def episode_markdown(state, episode, language='en'):
    evidence = read_episode(state, episode)
    zh = language == 'zh'
    choose = lambda cn, en: cn if zh else en
    labels = {
        'unknown': ('未知', 'unknown'), 'verified': ('已核实', 'verified'),
        'disproved': ('不支持独立表现', 'does not support independent performance'),
        'correct': ('正确', 'correct'), 'incorrect': ('错误', 'incorrect'), 'partial': ('部分', 'partial'),
        'uncertain': ('未确定', 'uncertain'), 'complete': ('完整', 'complete'),
        'autonomous': ('自主完成', 'autonomous'), 'guided': ('经引导完成', 'guided'),
        'restatement_after_reading': ('看解后复述', 'restatement after reading'),
        'redo_without_solution': ('不看解答重做', 'redo without solution'),
        'first': ('首次', 'first'), 'repeat': ('原题重做', 'repeat'), 'near_variant': ('近变式', 'near variant'),
        'far_transfer': ('远迁移', 'far transfer'), 'seen': ('已接触', 'seen'), 'not_seen': ('未接触', 'not seen'),
        'clean': ('已核无干扰', 'verified clean'), 'affected': ('受干扰', 'affected'),
        'yes': ('是', 'yes'), 'no': ('否', 'no'), 'failed': ('未通过', 'failed'),
        'concept': ('概念澄清', 'concept clarification'), 'reasoning_feedback': ('推理反馈', 'reasoning feedback'),
        'direction': ('方向帮助', 'direction'), 'reference': ('参考帮助', 'reference'), 'solution': ('解答', 'solution'),
        'before': ('答前', 'before answer'), 'during': ('作答中', 'during answer'), 'after': ('答后', 'after answer'),
    }
    def label(value):
        value = value if value is not None else 'unknown'
        pair = labels.get(value, (str(value), str(value)))
        return pair[0] if zh else pair[1]
    vector = evidence['effective_vector']
    heading = choose('### 当前证据状态\n\n', '### Current evidence\n\n')
    if vector is None:
        return heading + choose('尚无可确定的有效评价；原答与历史判断保留。\n\n',
                                'No unambiguous effective assessment; the original answer and judgments remain retained.\n\n') + credit_markdown(state, episode, language)
    understanding = vector['understanding']
    rows = [
        (choose('结果', 'Result'), label(vector['result']['verdict'])),
        (choose('帮助记录范围', 'Help coverage'), label(vector['help']['coverage'])),
        (choose('作答过程', 'Process'), label(vector['process']['mode'])),
        (choose('理解：依据 / 关键步骤 / 错因', 'Understanding: basis / key step / error'),
         ' / '.join(label(understanding.get(key, {}).get('status'))
                    for key in ('explain_basis', 'explain_key_step', 'identify_error'))),
        (choose('接触与题型', 'Exposure'), label(vector['exposure']['kind']) + ' / ' + label(vector['exposure']['prior_answer_contact'])),
        (choose('可靠性：完整性 / 答前判据 / 干扰', 'Reliability: completeness / prior criterion / interference'),
         ' / '.join(label(vector['reliability'].get(key))
                    for key in ('completeness', 'criterion_frozen_before_answer', 'interference'))),
        (choose('当前独立性', 'Current independence'), label(evidence['independent'])),
    ]
    for event in vector['help'].get('events', []):
        rows.append((choose('实际帮助', 'Recorded help'), label(event.get('level')) + ' / ' + label(event.get('relative_to_answer'))))
    if not (evidence.get('assessment') or {}).get('effective'):
        rows.append((choose('证据用途', 'Evidence use'), choose('历史或已撤回，不充当当前有效见证', 'Historical or withdrawn; not a current witness')))
    return heading + '\n'.join('- ' + name + ': ' + value for name, value in rows) + '\n\n' + credit_markdown(state, episode, language)


def credit_markdown(state, episode, language='en'):
    """Show retained credit and only exceptions attached to this actual answer."""
    from t2ag_next.domains.course.episode_evidence import answer_basis
    from t2ag_next.domains.course.retests import credits_for_episode
    basis = answer_basis(state, episode)
    if not basis:
        return ''
    course_id = basis['course_id']
    choose = lambda cn, en: cn if language == 'zh' else en
    rows = []
    linked = False
    for entity in state['objects'].values():
        plan = entity['data']
        if entity['kind'] != 'retest_plan' or plan.get('course_id') != course_id:
            continue
        execution = plan.get('execution') or {}
        items = [item for item in execution.get('items', [])
                 if isinstance(item, dict) and item.get('episode') == episode]
        linked = linked or bool(items)
        for issue in execution.get('exceptions', []):
            if not isinstance(issue, dict) or issue.get('status') != 'open':
                continue
            if issue.get('episode') != episode:
                continue
            linked = True
            rows.append(choose('开放异常', 'Open exception') + ': ' + str(issue['id']) +
                        ' — ' + str(issue['code']) + ' (' + str(entity['id']) + ')')
    credits = credits_for_episode(state, episode)
    missing_names = {
        'effective_assessment': ('当前有效评价', 'current effective assessment'),
        'actual_judgment': ('实际判断', 'actual judgment'),
        'help_or_completion_process': ('帮助范围或作答过程', 'help coverage or completion process'),
        'criterion_timing': ('答前判据依据', 'prior criterion evidence'),
        'variant_lineage': ('变式来源', 'variant lineage'),
        'uncontaminated_answer': ('无干扰证据', 'evidence of an uncontaminated answer'),
    }
    reason_names = {
        'effective_assessment': ('评价已撤回或仅属历史', 'assessment withdrawn or historical'),
        'criterion_timing': ('判据晚于原答', 'criterion followed the answer'),
        'variant_lineage': ('不属于可计次的新变式', 'not an eligible fresh variant'),
        'uncontaminated_answer': ('作答受到干扰', 'answer affected by interference'),
    }
    for credit in credits:
        rows.append(choose('保留计次', 'Retained credit') + ': ' + str(credit['mistake_id']) + ' / ' +
                    str(credit['credit_id'] or credit['legacy_index']) + ' — ' +
                    str(credit['recorded_result']) + ' / ' + str(credit['settlement_status']))
        rows.append(choose('当前计次资格', 'Current credit eligibility') + ': ' +
                    credit['current_eligibility'] + ' / ' + (credit['current_result'] or choose('未知', 'unknown')))
        if credit['missing']:
            rows.append(choose('待核依据', 'Evidence still needed') + ': ' + ', '.join(
                choose(*missing_names.get(key, (key, key))) for key in credit['missing']))
        if credit.get('reasons'):
            rows.append(choose('当前不能计次的原因', 'Current reasons for ineligibility') + ': ' + ', '.join(
                choose(*reason_names.get(key, (key, key))) for key in credit['reasons']))
        if credit['current_eligibility'] == 'unknown':
            rows.append(choose('当前依据不足以确认原计次资格；原记录保留。',
                               'Current evidence cannot confirm the retained credit’s eligibility; its original record remains.'))
        elif credit['recorded_result'] != credit['current_result']:
            rows.append(choose('当前证据与原计次不同；原记录保留，详查差异引用。',
                               'Current evidence differs from the retained credit; inspect its difference references.'))
    if linked and not credits:
        rows.append(choose('尚未关联正式计次；具体原因以异常记录和证据核对为准。',
                           'No formal credit linked yet; inspect the exception and evidence for the reason.'))
    if not rows:
        return ''
    return choose('### 复测计次与回访\n\n', '### Retest credit and follow-up\n\n') + \
        '\n'.join('- ' + row for row in rows) + '\n\n' + \
        choose('回访入口：', 'Follow-up: ') + '`read retest-executions ' + course_id + \
        '`; `read learning-evidence ' + basis['activity_id'] + '`\n\n'
