"""Executable local governance contracts; attributed decisions are not host identity.

No shell commands, arbitrary code, or caller-supplied PASS receipts execute here.
Historical text remains in the journal; diagnostic suggestions never delete data.

Since REL-030 (W-3) a learner instance keeps only issues, rules, completed
maintenance and changelog/journal history. Evolution, ADR, campaign, verdict,
case-matrix and version records, validation runs and imported reviews are
product governance kept as Markdown under development/governance/. Their old
records stay readable here; no action writes new ones. Negative evidence for a
check/tool claim is a development-side test reference whose format alone is
checked here (negative_test_ref).
"""
from copy import deepcopy
from datetime import date, datetime, timezone
import re

from t2ag_next import action_registry
from t2ag_next.core.instance_layout import KIND_STREAMS, LEGACY_KIND_STREAMS
from t2ag_next.domains.course.episode_evidence import scope_anchor
from t2ag_next.core.model import DomainError, fields, get, key, put, require, require_student, version
from t2ag_next.core.digests import digest
from t2ag_next.domains.common import _read, _new, _all, _provenance
from .contract import EVIDENCE_KINDS, LEGACY_ACTIONS, RETIRED_CHECK_FAMILIES, RETIRED_KINDS

STRIKE_LIMIT = 2
PROTECTION = {'ordinary', 'core', 'meta'}
# Stored by older writers; kept in old records, never written by new ones (REL-030 §3.3).
RETIRED_NEGATIVE_FIELDS = {'negative_validation_id', 'negative_evidence'}
_TEST_REF = re.compile(r'tests/(?:[A-Za-z0-9_]+/)*[A-Za-z0-9_]+\.py::[A-Za-z_][A-Za-z0-9_]*(?:::[A-Za-z_][A-Za-z0-9_]*)?')


def _text(value, name):
    require(isinstance(value, str) and bool(value.strip()), 'GOVERNANCE_TEXT', f'Provide nonempty {name}.')


def _time(value):
    try:
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        require(dt.tzinfo is not None, 'GOVERNANCE_TIME', 'Timezone is required.')
        return dt
    except (TypeError, AttributeError, ValueError) as exc:
        raise DomainError('GOVERNANCE_TIME', 'Use an ISO timestamp with timezone.') from exc


def _now(): return datetime.now(timezone.utc)


def _approval(r, subject):
    actor = require_student(r)
    # The caller interprets the actual statement and selects the named action.
    # A keyword match cannot establish that interpretation or host identity.
    return {**actor,'authorization_evidence_class':'agent_attributed','host_identity_authenticated':False}


def _ref_identity(ref):
    if "scope_anchor" in ref:
        return ("anchor", digest(ref["scope_anchor"]))
    return (ref["kind"], ref["id"])


def _refs(s, r, refs):
    require(isinstance(refs, list) and bool(refs), 'GOVERNANCE_EVIDENCE', 'Actual source references are required.')
    result = []
    for ref in refs:
        require(isinstance(ref, dict), 'GOVERNANCE_REFERENCE', 'Use a kind/id reference or scope_anchor.')
        if action_registry.CURRENT >= 6 and set(ref) == {"scope_anchor"}:
            result.append({"scope_anchor": scope_anchor(ref["scope_anchor"]), "verification": "attributed"})
            continue
        require(set(ref) == {"kind", "id"}, 'GOVERNANCE_REFERENCE', 'Use exact kind/id references.')
        kind, identity = ref["kind"], ref["id"]
        key(kind, identity)
        if action_registry.CURRENT >= 6:
            stream = KIND_STREAMS.get(kind, LEGACY_KIND_STREAMS.get(kind))
            require(stream is not None, 'GOVERNANCE_REFERENCE', 'Use a registered object kind or an open scope_anchor.')
            # Ambiguous kinds can live on either stream. Presence in the
            # isolated governance state establishes the local interpretation.
            if stream == "transactions" or (
                kind in {"history", "migration_recovery"} and key(kind, identity) not in s["objects"]
            ):
                result.append({**ref, "verification": "attributed"})
                continue
        _read(s, r, kind, identity)
        result.append({**ref, "version": version(s, kind, identity)})
    require(len({_ref_identity(x) for x in result}) == len(result), 'DUPLICATE_EVIDENCE',
            'Repeated pointers are not independent evidence.')
    return result


def _negative_ref(p):
    """Negative evidence of a check/tool claim: a development-side test reference.

    The package carries no tests/, so only the reference format is checked here;
    whether the test exists and exercises this rejection is for the regression
    run and release review (REL-030 §3.3 B3).
    """
    fields(p, 'negative_test_ref', 'implementation_ref')
    implementation, ref = p['implementation_ref'], p['negative_test_ref']
    from t2ag_next.runtime_registry import has_implementation
    known = has_implementation(implementation)
    require(known, 'GOVERNANCE_IMPLEMENTATION', 'Implementation must resolve to an actual registered action/check.')
    require(isinstance(ref, str) and _TEST_REF.fullmatch(ref) is not None, 'GOVERNANCE_NEGATIVE',
            'Name the negative test as tests/<file>.py::<class or function>[::<method>]; only its format is checked here.')
    return {'test_ref': ref, 'format_checked': True, 'semantic_truth_proven': False}


def validate_dispatch(s,r):
    """Host dispatch calls this for every public domain mutation, under its lock.

    Campaign envelopes no longer stop learner writes (REL-030 §3.3); the weak
    legacy mutations stay refused so they cannot return through dispatch.
    """
    require(r.get('action') not in LEGACY_ACTIONS, 'GOVERNANCE_ACTION_REQUIRED', 'Use the governed gov.* action; the legacy weak mutation is not public authority.')


def _history(s,r,identity,before):
    return _new(s,'governance_history',f'{identity}/r{s["revision"]+1}',{'subject':identity,'before':before,'actor':_provenance(r)})


RULE_FIELDS = {'body','clauses','enforcement','consumer_refs','failure_signal','enforcement_type',
               'decision_owner','actual_executor','evidence','wake','stale','bypass','accepted_risk',
               'implementation_ref','negative_test_ref'}
RULE_CLAIM_FIELDS = {'body','clauses','enforcement','failure_signal','enforcement_type','decision_owner',
                     'actual_executor','implementation_ref','negative_test_ref','bypass'}


def _rule_contract(s,r,p,identity):
    fields(p,'body','owner','protection','clauses','enforcement','consumer_refs','failure_signal',
           'enforcement_type','decision_owner','actual_executor','evidence','wake','stale','bypass')
    for name in ('body','owner','failure_signal','decision_owner','actual_executor','wake','bypass'): _text(p[name],name)
    require(isinstance(p['enforcement_type'],list) and bool(p['enforcement_type']) and set(p['enforcement_type'])<={'language','gate','program'},'RULE_ENFORCEMENT_AXES','Language, gate and program are independent applicable axes, not an exclusive taxonomy.')
    require(isinstance(p['stale'],list) and {'object_change','validator_change'}<=set(p['stale']),'RULE_STALENESS','Declare object and validator changes as invalidation events.')
    require(p['protection'] in PROTECTION,'RULE_PROTECTION','Use meta/core/ordinary protection.')
    require(isinstance(p['clauses'],dict) and bool(p['clauses']) and all(isinstance(k,str) and k and isinstance(v,str) and v.strip() for k,v in p['clauses'].items()),'RULE_CLAUSES','Keep each normative semantic clause under a stable ID.')
    require(not any(i!=identity and d.get('owner')==p['owner'] and d.get('body')==p['body'] for i,d in _all(s,'rule')),'RULE_DUPLICATE','One canonical rule owner; projections are references.')
    def references(value):
        require(isinstance(value, list) and bool(value), 'GOVERNANCE_REFERENCE', 'Provide actual source references.')
        refs = []
        for row in value:
            require(isinstance(row, dict), 'GOVERNANCE_REFERENCE', 'Provide an object reference.')
            if action_registry.CURRENT >= 6:
                refs.append({k: v for k, v in row.items() if k not in {"version", "verification"}})
            else:
                require({"kind", "id"} <= row.keys() <= {"kind", "id", "version"},
                        'GOVERNANCE_REFERENCE', 'Use actual kind/id references; stored version annotations are resolved again.')
                refs.append({"kind": row["kind"], "id": row["id"]})
        return _refs(s, r, refs)
    evidence=references(p['evidence']); refs=references(p['consumer_refs'])
    require(p['enforcement'] in {'check','tool','context','prose'},'ENFORCEMENT','Unknown enforcement.')
    proof=None
    if p['enforcement'] in {'check','tool'}:
        proof=_negative_ref(p)
        require('program' in p['enforcement_type'] and p['actual_executor']==p['implementation_ref'],'RULE_EXECUTOR','A program claim must identify the verified implementation actually enforcing it.')
    elif 'program' in p['enforcement_type']:
        raise DomainError('RULE_FALSE_PROGRAM','A prose/context condition cannot claim program enforcement without verified implementation evidence.')
    else:
        _text(p.get('accepted_risk'),'accepted soft-enforcement risk')
    contract={k:v for k,v in deepcopy(p).items() if k not in RETIRED_NEGATIVE_FIELDS}
    return {**contract,'consumer_refs':refs,'evidence':evidence,'verified_negative':proof}


def _issue_counts(d):
    return len(d.get('occurrences',[])), d.get('remedy_since')


def _maintenance_complete(s, r):
    """One completed maintenance item, with only explicitly selected closures."""
    p = r['payload']
    names = ('id', 'occurred_at', 'title', 'change', 'reason', 'validation', 'issue_ids', 'work_order')
    fields(p, *names)
    for name in names:
        if name != 'issue_ids':
            _text(p[name], name)
    try:
        require(date.fromisoformat(p['occurred_at']).isoformat() == p['occurred_at'],
                'MAINTENANCE_DATE', 'Use YYYY-MM-DD for the actual maintenance date.')
    except ValueError as exc:
        raise DomainError('MAINTENANCE_DATE', 'Use YYYY-MM-DD for the actual maintenance date.') from exc
    issue_ids = p['issue_ids']
    require(isinstance(issue_ids, list) and all(isinstance(i, str) and i.strip() for i in issue_ids)
            and len(set(issue_ids)) == len(issue_ids),
            'MAINTENANCE_ISSUES', 'Use distinct existing issue identities; an improvement may use an empty list.')
    resolutions = p.get('resolutions', [])
    require(isinstance(resolutions, list) and all(isinstance(row, dict) for row in resolutions),
            'MAINTENANCE_RESOLUTIONS', 'Use a list of explicit gov.issue.resolve payloads.')
    resolved_ids = []
    for resolution in resolutions:
        fields(resolution, 'id')
        require(resolution['id'] in issue_ids and resolution['id'] not in resolved_ids,
                'MAINTENANCE_RESOLUTIONS', 'Resolve each selected related issue at most once.')
        resolved_ids.append(resolution['id'])
    submitted = {name: deepcopy(p[name]) for name in names}
    submitted['resolutions'] = deepcopy(resolutions)
    if 'version' in p:
        _text(p['version'], 'version')
        submitted['version'] = p['version']
    fingerprint = digest(submitted)
    if get(s, 'history', p['id'], False) is not None:
        previous = _read(s, r, 'history', p['id'])
        require(previous.get('completion_sha256') == fingerprint,
                'MAINTENANCE_ID_REUSED', 'This maintenance ID already records different content; retain the original record.')
        # The new request receives an empty-change receipt. It cannot rewrite
        # recorded_at or re-close an issue that may since have recurred.
        return []
    for issue_id in issue_ids:
        _read(s, r, 'issue', issue_id)
    effects = []
    for resolution in resolutions:
        child = {**r, 'action': 'gov.issue.resolve', 'payload': resolution}
        validate_dispatch(s, child)
        effects.extend(plan(s, child))
    recorded_at = _now().isoformat()
    body = '\n\n'.join([
        '# ' + p['title'],
        'Occurred: ' + p['occurred_at'] + '\nRecorded: ' + recorded_at,
        *(['Version: ' + p['version']] if 'version' in p else []),
        '## Change\n' + p['change'], '## Reason\n' + p['reason'],
        '## Validation\n' + p['validation'],
        'Related issues: ' + (', '.join(issue_ids) or 'None'),
        'Resolved issues: ' + (', '.join(resolved_ids) or 'None'),
        'Work order: ' + p['work_order'],
    ])
    history_request = {**r, 'action': 'gov.history.record',
                       'payload': {'id': p['id'], 'category': 'changelog', 'body': body}}
    validate_dispatch(s, history_request)
    history = plan(s, history_request)[0]
    history['data'].update({name: deepcopy(value) for name, value in submitted.items()
                            if name not in {'id', 'resolutions'}})
    history['data'].update(recorded_at=recorded_at, resolved_issue_ids=resolved_ids,
                           completion_sha256=fingerprint)
    return effects + [history]


def plan(s,r):
    action,p=r['action'],r['payload']; fields(p,'id'); identity=p['id']; actor={**_provenance(r),'authorization_evidence_class':'agent_attributed','host_identity_authenticated':False}
    if action=='gov.issue.open':
        fields(p, 'problem', 'scope', 'category')
        require(p['category']=='system', 'ISSUE_CATEGORY', 'Knowledge errors and feelings belong to their learning/profile domains.')
        if action_registry.CURRENT < 6:
            fields(p, 'root_cause', 'evidence_refs')
        else:
            _text(p['problem'], 'observed problem')
        cause = p.get('root_cause', 'unknown')
        _text(cause, 'root cause')
        root = cause.strip().casefold()
        if action_registry.CURRENT < 6 or root != 'unknown':
            require(not any(d.get('root_cause', '').strip().casefold() == root for _, d in _all(s, 'issue')),
                    'ISSUE_ALREADY_EXISTS', 'Recur the existing root-cause identity, including resolved history.')
        supplied = p.get('evidence_refs', [])
        refs = [] if action_registry.CURRENT >= 6 and supplied == [] else _refs(s, r, supplied)
        issue = {'problem': p['problem'], 'root_cause': cause, 'scope': p['scope'], 'status': 'open',
                 'occurrences': [{'evidence_refs': refs, 'actor': actor}], 'reopen_count': 0,
                 'closure': 'open', 'playbook_status': 'pending'}
        if action_registry.CURRENT >= 6:
            issue['category'] = p['category']
            if 'scope_anchor' in p:
                issue['scope_anchor'] = scope_anchor(p['scope_anchor'])
        return [_new(s, 'issue', identity, issue)]
    if action=='gov.issue.recur':
        d=_read(s,r,'issue',identity); refs=_refs(s,r,p.get('evidence_refs'))
        d['reopen_count']=d.get('reopen_count',0)+(d.get('status')=='resolved')
        d.setdefault('occurrences',[]).append({'evidence_refs':refs,'actor':actor}); d.update(status='open',closure='open')
        return [put('issue',identity,d)]
    if action=='gov.issue.resolve':
        d=_read(s,r,'issue',identity); fields(p,'resolution','enforcement','playbook_status','evidence_refs')
        require(d.get('status')=='open','ISSUE_STATE','Only an open issue can be resolved.')
        if action_registry.CURRENT >= 6:
            _text(p['resolution'], 'resolution')
        refs=_refs(s,r,p['evidence_refs']); count,baseline=_issue_counts(d)
        enforcement=p['enforcement']; require(enforcement in {'check','tool','context','prose'},'ENFORCEMENT','Unknown enforcement.')
        settlement=p['playbook_status']; require(isinstance(settlement,dict) and settlement.get('kind') in {'extracted','not_applicable'},'ISSUE_SETTLEMENT','Record extracted owner or a specific non-applicability reason.')
        if settlement['kind']=='extracted':
            rule=_read(s,r,'rule',settlement.get('rule_id')); require(rule.get('status')=='active','ISSUE_SETTLEMENT','Extraction must point to a live canonical rule.')
            settlement={**settlement,'normative_revision':rule.get('normative_revision','unknown')}
        else: _text(settlement.get('reason'),'why extraction is not applicable')
        if enforcement in {'prose','context'}:
            strikes=count-baseline if type(baseline) is int else 0
            require(count < STRIKE_LIMIT + 1 and strikes < STRIKE_LIMIT,
                    'ISSUE_STRIKES', 'Two recurrences of the same issue require an actual check/tool landing.')
            fields(p,'accepted_risk'); _text(p['accepted_risk'],'accepted soft-enforcement risk')
            if baseline is None: d['remedy_since']=count
            proof=None
        else:
            fields(p,'failure_signal')
            proof=_negative_ref(p)
        d.update(status='resolved',resolution=p['resolution'],closure=enforcement,enforcement=enforcement,
                 playbook_status=deepcopy(settlement),verification=proof,evidence_refs=refs,accepted_risk=p.get('accepted_risk'),resolved_by=actor)
        return [put('issue',identity,d)]
    if action=='gov.rule.register':
        contract=_rule_contract(s,r,p,identity)
        contract.update(status='active',provenance=actor,uses=[],normative_revision=s['revision']+1,
                        host_identity_authenticated=False)
        if contract['verified_negative']:
            contract['verified_negative']['normative_revision']=contract['normative_revision']
        return [_new(s,'rule',identity,contract)]
    if action=='gov.rule.update':
        d=_read(s,r,'rule',identity); fields(p,'patch','reason'); _text(p['reason'],'revision reason')
        require(d.get('status')=='active' and not d.get('managed_by') and not d.get('history_only') and not d.get('legacy'),
                'RULE_UPDATE_SCOPE','Revise an active custom rule; managed and imported historical material keep their own authority.')
        changes=p['patch']; require(isinstance(changes,dict) and bool(changes) and set(changes)<=RULE_FIELDS,
                'RULE_UPDATE_FIELDS','Only normative fields can change; owner, protection, status and usage retain their identities.')
        require(any(d.get(k)!=v for k,v in changes.items()),'RULE_UPDATE_EMPTY','The patch must revise the specification.')
        decision=_approval(r,'rule revision')
        # Old negative_validation_id / negative_evidence stay only in the earlier version (REL-030 §3.3).
        before=deepcopy(d); merged={k:v for k,v in {**d,**deepcopy(changes)}.items() if k not in RETIRED_NEGATIVE_FIELDS}
        changed_claim=any(d.get(k)!=merged.get(k) for k in RULE_CLAIM_FIELDS)
        contract=_rule_contract(s,r,merged,identity)
        if changed_claim and (d.get('enforcement') in {'check','tool'} or merged.get('enforcement') in {'check','tool'}):
            _text(p.get('negative_review'),'review of negative evidence relevance to this changed claim')
        if d.get('protection') in {'core','meta'}:
            fields(p,'changelog_id','implementation_ref','failure_signal')
            log=_read(s,r,'history',p['changelog_id'])
            require(log.get('category')=='changelog','RULE_REVISION_EVIDENCE','Protected changes need an actual changelog.')
            _negative_ref(p)
        contract.update(normative_revision=s['revision']+1,revision_reason=p['reason'],revision_decision=decision,
                        negative_review=p.get('negative_review'))
        if contract['verified_negative']:
            contract['verified_negative'].update(normative_revision=contract['normative_revision'],
                                                relevance_review=p.get('negative_review'),semantic_truth_proven=False)
        history=_history(s,r,'rule/'+identity,before)
        history['data'].update(reason=p['reason'],after_normative_revision=contract['normative_revision'])
        return [history,put('rule',identity,contract)]
    if action=='gov.rule.use':
        d=_read(s,r,'rule',identity); fields(p,'use_ref','used_at'); _time(p['used_at'])
        require(d['status']=='active','RULE_RETIRED','Retired rules remain history, not live authority.')
        refs=_refs(s,r,[p['use_ref']]); token=refs[0]
        anchor=d.get('normative_revision','unknown')
        if 'use_id' in p:
            _text(p['use_id'],'use event identity'); fields(p,'normative_revision')
            require(p['normative_revision']==anchor,'RULE_REVISION_CHANGED','Attribute this use to the specification actually seen; re-read after a revision.')
            require(not any(x.get('use_id')==p['use_id'] for x in d.get('dated_uses',[])), 'DUPLICATE_USE','A use event is counted once.')
        else:
            require(not any(_ref_identity(x['reference']) == _ref_identity(token) for x in d.get('dated_uses',[])),'DUPLICATE_USE','Legacy uses count a reference once; supply use_id and the seen normative_revision for a new use event.')
        d.setdefault('dated_uses',[]).append({'use_id':p.get('use_id'),'reference':token,'used_at':p['used_at'],
                                              'normative_revision':anchor,'actor':actor})
        return [put('rule',identity,d)]
    if action=='gov.rule.migrate':
        d=_read(s,r,'rule',identity); fields(p,'semantic_map','map_sha256','consumer_refs','reason','automatic')
        require(d.get('status')=='active' and d.get('clauses'),'RULE_MIGRATION','Map an active rule with explicit semantic clause identities.')
        require(type(p['automatic']) is bool and p['automatic'] is False,'RULE_AUTOMATIC_RETIRE','Rule migration is never automatic deletion or archiving.')
        _approval(r,'rule migration')
        mapping=p['semantic_map']; require(digest(mapping)==p['map_sha256'],'RULE_MIGRATION_BINDING','Bind the exact reviewed semantic map.')
        require(isinstance(mapping,list) and len(mapping)==len(d['clauses']) and {x.get('clause_id') for x in mapping}==set(d['clauses']),'RULE_MIGRATION_CLOSURE','Map every original clause exactly once.')
        for row in mapping:
            require(row.get('disposition') in {'keep','sink','retire'},'RULE_DISPOSITION','Unknown semantic destination.')
            if row['disposition']=='retire': _text(row.get('reason'),'explicit retired meaning and rationale')
            else:
                fields(row,'destination_id','destination_clause_id','semantic_explanation')
                require(row['destination_id']!=identity,'RULE_SELF_REPLACEMENT','A retired owner cannot replace itself.')
                target=_read(s,r,'rule',row['destination_id'])
                require(target.get('status')=='active' and row['destination_clause_id'] in target.get('clauses',{}),'RULE_DESTINATION','Destination must resolve to a live canonical semantic clause.')
        refs=_refs(s,r,p['consumer_refs'])
        if d.get('protection') in {'core','meta'}:
            fields(p,'changelog_id','implementation_ref','failure_signal')
            log=_read(s,r,'history',p['changelog_id']); require(log.get('category')=='changelog','RULE_REVISION_EVIDENCE','Protected changes need an actual changelog.')
            _negative_ref(p)
        before=deepcopy(d); d.update(status='retired',migration={**deepcopy(p),'consumer_refs':refs,'approved_by':actor,'machine_semantic_equivalence':False})
        return [_history(s,r,'rule/'+identity,before),put('rule',identity,d)]
    if action=='gov.maintenance.complete':
        return _maintenance_complete(s, r)
    if action == 'journal.record':
        fields(p, 'body')
        _text(p['body'], 'journal body')
        require_student(r)
        return [_new(s, 'history', identity, {'category': 'journal', 'body': p['body'], 'provenance': actor, 'indexable': True})]
    if action == 'gov.history.record':
        fields(p, 'category', 'body')
        allowed = {'changelog'} if action_registry.CURRENT >= 6 else {'journal', 'changelog'}
        require(p['category'] in allowed, 'HISTORY_CATEGORY', 'Use gov.history.record for maintenance changelogs and journal.record for personal history.')
        if p['category'] == 'journal':
            require_student(r)
        return [_new(s, 'history', identity, {'category': p['category'], 'body': p['body'], 'provenance': actor, 'indexable': True})]
    raise DomainError('UNKNOWN_ACTION',action)


def issue_findings(s):
    """The `issues` doctor family (REL-030 §4.1, N6): issue records stay in the instance.

    rule.usage, verdict.* and campaign.stopped_budget left with the governance family; the
    A repeated issue requires program landing even before its first soft remedy.
    The old baseline remains readable; reopening retains its enforcement history.
    """
    findings=[]
    for identity,d in _all(s,'issue'):
        count,baseline=_issue_counts(d)
        landed = d.get('status') == 'resolved' and d.get('closure') in {'check', 'tool'}
        failed_soft = (not landed and type(baseline) is int and count-baseline >= STRIKE_LIMIT
                       and (d.get('closure') in {'prose', 'context'} or d.get('enforcement') in {'prose', 'context'}))
        if failed_soft:
            findings.append({'code':'issue.failed_soft_remedy','status':'FAIL','message':'Two recurrences after the prose remedy require a program landing.','object':identity})
        elif count >= STRIKE_LIMIT + 1 and not landed:
            findings.append({'code':'issue.machine_landing_due','status':'FAIL','message':'Two recurrences of the same issue require an actual check/tool landing.','object':identity})
        elif count>=2 and d.get('playbook_status') in (None,'pending'):
            findings.append({'code':'issue.extraction_due','status':'WARN','message':'Repeated root cause needs an explicit extraction or non-applicability decision.','object':identity})
    return findings


ACTIONS={'gov.issue.open','gov.issue.recur','gov.issue.resolve','gov.rule.register','gov.rule.update','gov.rule.use','gov.rule.migrate','gov.history.record','gov.maintenance.complete','journal.record'}
ENTITY_KINDS={'issue','rule','history','governance_history','evolution','adr','campaign','case_matrix','version_record',*EVIDENCE_KINDS}
DOMAIN_DECLARATION = {
    "order": 9,
    "kinds": ENTITY_KINDS | {"validation"},
    "checks": {"domain_references": (ENTITY_KINDS - {"issue"}) | {"validation"},
               "issues": {"issue", "history"}},
}
