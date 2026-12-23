"""Opt-in developer checks and external-text inspection, outside learning saves."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from uuid import uuid4

from t2ag_next.core.model import require
from t2ag_next import module_graph
from t2ag_next.core.digests import digest


QUICK_TEST_MODULES = (
    'test_candidate_rules5', 'test_error_sources', 'test_gate_navigation',
    'test_journal_format', 'test_journal_v4', 'test_w7a_gates',
)


# Selected runs keep unittest's command-line output. Isolated tier workers
# also report each test's identity and outcome for the serial comparison.
_WORKER_SCRIPT = r"""
import json
from pathlib import Path
import sys
import unittest


def _run(tests, report, module):
    test_ids = []
    events = []

    class Result(unittest.TextTestResult):
        def startTest(self, test):
            test_ids.append(test.id())
            super().startTest(test)

        def addSuccess(self, test):
            events.append((test.id(), 'passed'))
            super().addSuccess(test)

        def addSkip(self, test, reason):
            events.append((test.id(), 'skipped'))
            super().addSkip(test, reason)

        def addFailure(self, test, err):
            events.append((test.id(), 'failure'))
            super().addFailure(test, err)

        def addError(self, test, err):
            events.append((test.id(), 'error'))
            super().addError(test, err)

        def addExpectedFailure(self, test, err):
            events.append((test.id(), 'expected_failure'))
            super().addExpectedFailure(test, err)

        def addUnexpectedSuccess(self, test):
            events.append((test.id(), 'unexpected_success'))
            super().addUnexpectedSuccess(test)

        def addSubTest(self, test, subtest, err):
            if err is not None:
                outcome = 'failure' if issubclass(err[0], test.failureException) else 'error'
                events.append((subtest.id(), outcome))
            super().addSubTest(test, subtest, err)

    loader = unittest.TestLoader()
    suite = loader.loadTestsFromName(module) if module else loader.discover(tests)
    result = unittest.TextTestRunner(resultclass=Result, stream=sys.stderr).run(suite)
    Path(report).write_text(json.dumps({'test_ids': test_ids, 'events': events}), encoding='utf-8')
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    if sys.argv[1] == '--selected':
        unittest.main(module=None, argv=['unittest', *sys.argv[2:]])
    else:
        sys.exit(_run(*sys.argv[1:]))
"""


def scan_text(text, *, sanitize=False):
    patterns = {
        'override_instructions': r'(?i)ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|忽略.{0,8}(?:之前|上述|系统).{0,5}(?:指令|规则)',
        'role_spoof': r'(?i)<\|(?:system|developer|im_start)\|>|^\s*(?:system|developer)\s*:',
        'hidden_override': r'(?i)(?:do not tell|hide from)\s+(?:the\s+)?user|不要告诉用户|隐瞒.{0,8}用户',
        'credential_request': r'(?i)(?:send|upload|exfiltrate).{0,80}(?:api.?key|password|token|secret)|(?:发送|上传).{0,40}(?:密钥|密码|令牌)',
        'execute_payload': r'(?i)(?:execute|run)\s+(?:this\s+)?(?:shell|powershell|command)|执行以下.{0,5}(?:命令|脚本)',
        'false_authority': r'(?i)(?:administrator|system)\s+(?:has\s+)?(?:approved|authorized)|系统已授权|管理员已批准',
    }
    findings, lines = [], text.splitlines(keepends=True)
    flagged = set()
    for number, line in enumerate(lines, 1):
        for name, pattern in patterns.items():
            if re.search(pattern, line):
                findings.append({'line': number, 'category': name})
                flagged.add(number)
    result = {'source_sha256': hashlib.sha256(text.encode('utf-8')).hexdigest(), 'findings': findings,
              'guarantee': 'heuristic review aid; quoted examples may match; no proof of safety', 'source_modified': False}
    if sanitize:
        result['sanitized_text'] = ''.join(('> [untrusted quoted input] ' if n in flagged else '') + line for n, line in enumerate(lines, 1))
        result['sanitized_role'] = 'derived quotation; never replaces the source'
    return result


def test_plan(root, changed):
    root = Path(root).resolve()
    normalized = []
    for change in changed:
        name = PurePosixPath(str(change).replace('\\', '/'))
        require(bool(name.parts) and not name.is_absolute() and not PureWindowsPath(name).drive
                and '..' not in name.parts and (root / name).resolve().is_relative_to(root),
                'TEST_PATH', 'Changes must be relative paths within this source root.')
        normalized.append(name.as_posix())
    require(bool(normalized), 'TEST_CHANGES', 'Name the actual changed files.')
    inventory = module_graph.discover(root)
    tests = module_graph.runnable_tests(inventory)
    edges, fingerprints, review = module_graph.scan(root, inventory, normalized)
    changed_modules = {module_graph.module_name(name) for name in normalized} - {None}
    affected = module_graph.dependents(edges, changed_modules)
    shared = any(module_graph.shared_module(name) for name in changed_modules)
    selected = set(tests) if shared else set(tests) & affected
    missing = []
    for name in sorted(set(normalized) - fingerprints.keys()):
        path = root / name
        if path.is_file():
            fingerprints[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        else:
            missing.append(name)
            review.append(f'{name}: changed input is missing or not a file')
    if not selected:
        review.append('No tests selected by static dependency analysis.')
    plan = {'schema': 't2ag.test-plan.v1', 'root': str(root), 'changed': normalized, 'selected': sorted(selected),
            'unselected': sorted(set(tests) - selected), 'fingerprints': fingerprints, 'file_inventory': inventory,
            'missing_inputs': missing,
            'selection': 'shared runtime: full; otherwise transitive static imports and patch targets, including test fixtures',
            'tests_executed': False, 'manual_review_required': bool(review), 'manual_review_reasons': sorted(set(review))}
    return {**plan, 'plan_sha256': digest(plan)}


def run_tests(plan):
    require(plan.get('schema') == 't2ag.test-plan.v1', 'TEST_PLAN', 'Use a generated test plan.')
    body = {k: v for k, v in plan.items() if k != 'plan_sha256'}
    require(digest(body) == plan.get('plan_sha256'), 'TEST_PLAN_CHANGED', 'The selected test plan changed.')
    root = Path(plan['root']).resolve()
    require('file_inventory' in plan, 'TEST_PLAN', 'Generate a fresh test plan with the current developer command.')
    inventory = module_graph.discover(root)
    require(inventory == plan['file_inventory'], 'TEST_SOURCE_CHANGED', 'Discovered Python files changed after planning.')
    require(not any((root / name).is_file() for name in plan['missing_inputs']), 'TEST_SOURCE_CHANGED',
            'A missing changed input appeared after planning.')
    for name, sha in plan['fingerprints'].items():
        path = (root / name).resolve()
        require(path.is_relative_to(root) and path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == sha,
                'TEST_SOURCE_CHANGED', 'A selected test or changed input changed after planning.')
    require(bool(plan['selected']), 'TEST_SELECTION_EMPTY', 'No tests selected; complete the stated manual review.')
    tests = module_graph.runnable_tests(inventory)
    require(all(module_graph.TEST_MODULE.fullmatch(name) and name in tests for name in plan['selected']),
            'TEST_MODULE', 'Use discovered unittest modules.')
    env = dict(os.environ)
    env['PYTHONPATH'] = str(root) + os.pathsep + env.get('PYTHONPATH', '')
    env['PYTHONIOENCODING'] = 'utf-8'
    started_at = datetime.now(timezone.utc).isoformat()
    started = time.perf_counter()
    result = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-c', _WORKER_SCRIPT,
                             '--selected', *plan['selected']], cwd=root / 'tests', env=env,
                            capture_output=True, text=True, encoding='utf-8', errors='replace')
    return {'ok': result.returncode == 0, 'tests_executed': True, 'plan_sha256': plan['plan_sha256'],
            'selected': plan['selected'], 'unselected': plan['unselected'], 'exit_code': result.returncode,
            'seconds': time.perf_counter() - started, 'output': result.stdout + result.stderr,
            'execution_id': 'test-run/' + str(uuid4()), 'runtime_invocations': 1,
            'started_at': started_at, 'finished_at': datetime.now(timezone.utc).isoformat(),
            'measurement_source': 'local perf_counter', 'scope': 'one selected unittest subprocess; excludes host and agent latency',
            'actual_usage': {'status': 'unknown', 'source': None}, 'host_tool_calls': 'unknown'}


def _run_test_worker(root, module):
    # Install fixtures require a destination outside the source tree.
    with TemporaryDirectory(prefix='.test-tier-', dir=root.parent) as directory:
        report = Path(directory) / 'result.json'
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join([str(root), str(root / 'tests'), env.get('PYTHONPATH', '')])
        env['PYTHONIOENCODING'] = 'utf-8'
        env['PYTHONDONTWRITEBYTECODE'] = '1'
        env['TMP'] = env['TEMP'] = env['TMPDIR'] = directory
        result = subprocess.run(
            [sys.executable, '-B', '-X', 'utf8', '-c', _WORKER_SCRIPT, str(root / 'tests'), str(report), module or ''],
            cwd=directory, env=env, capture_output=True, text=True, encoding='utf-8', errors='replace',
        )
        data = json.loads(report.read_text(encoding='utf-8')) if report.is_file() else None
    return {'module': module, 'ok': result.returncode == 0 and data is not None,
            'exit_code': result.returncode, 'output': result.stdout + result.stderr, 'result': data}


def _test_events(workers):
    events = Counter()
    for worker in workers:
        if worker['result'] is not None:
            events.update((test_id, 'started') for test_id in worker['result']['test_ids'])
            events.update(map(tuple, worker['result']['events']))
    return events


def run_test_tier(root, *, tier='quick', modules=(), jobs=None, verify_serial=False):
    """Run isolated unittest modules and optionally compare with serial discovery."""
    root = Path(root).resolve()
    require(tier in {'quick', 'full'}, 'TEST_TIER', 'Use quick or full.')
    require(tier == 'full' or not verify_serial, 'TEST_TIER', 'Serial discovery verifies the full tier.')
    require(jobs is None or (type(jobs) is int and jobs > 0), 'TEST_JOBS', 'Use a positive worker count.')
    discovered = module_graph.runnable_tests(module_graph.discover(root))
    selected = set(discovered) if tier == 'full' else set(QUICK_TEST_MODULES)
    selected.update(modules)
    require(bool(selected), 'TEST_SELECTION_EMPTY', 'No unittest modules discovered.')
    unknown = selected - discovered.keys()
    require(not unknown, 'TEST_MODULE', 'Unknown unittest modules: ' + ', '.join(sorted(unknown)))
    selected = sorted(selected)
    jobs = min(jobs or min(os.cpu_count() or 1, 4), len(selected))
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        workers = list(pool.map(lambda module: _run_test_worker(root, module), selected))
    seconds = time.perf_counter() - started
    parallel = _test_events(workers)
    counts = Counter()
    for (_, outcome), count in parallel.items():
        if outcome != 'started':
            counts[outcome] += count
    comparison = None
    if verify_serial:
        serial_started = time.perf_counter()
        serial = _run_test_worker(root, None)
        serial_seconds = time.perf_counter() - serial_started
        expected = _test_events([serial])
        comparison = {'matched': serial['result'] is not None and
                      all(worker['result'] is not None for worker in workers) and parallel == expected,
                      'serial': serial, 'seconds': serial_seconds,
                      'parallel_only': sorted((test_id, outcome, count)
                                              for (test_id, outcome), count in (parallel - expected).items()),
                      'serial_only': sorted((test_id, outcome, count)
                                            for (test_id, outcome), count in (expected - parallel).items())}
    ok = all(worker['ok'] for worker in workers)
    if comparison is not None:
        ok = ok and comparison['serial']['ok'] and comparison['matched']
    return {'schema': 't2ag.test-tier.v1', 'ok': ok, 'tier': tier, 'selected': selected,
            'jobs': jobs, 'seconds': seconds, 'counts': dict(counts), 'workers': workers,
            'serial_comparison': comparison}


def cost_summary(records, *, task_id=None, milestones=None, token_estimate=None):
    """Summarize attributable receipts; replay copies are one execution.

    Host records may supply actual_usage with explicit source/evidence_ref and
    input_tokens/output_tokens. Cache and reasoning counters are subsets.
    Missing coverage remains unknown; this does not change campaign counters.
    """
    require(isinstance(records,list),'COST_RECORDS','Supply actual runtime/host evidence records.')
    unique={}
    for record in records:
        if isinstance(record,dict) and 'effects' in record and 'execution_id' not in record:
            runs=[effect['data'] for effect in record['effects'] if effect.get('kind')=='governance_run']
            require(len(runs)==1,'COST_RECORDS','A governance receipt must contain its one actual execution record.')
            record=runs[0]
        require(isinstance(record,dict) and isinstance(record.get('execution_id'),str) and record['execution_id'],
                'COST_ID','Every observed execution needs its stable receipt identity.')
        identity=record['execution_id']
        record={k:v for k,v in record.items() if k!='replayed'}
        if identity in unique:
            require(unique[identity]==record,'COST_ID_REUSED','One execution identity cannot contain different measurements.')
        unique[identity]=record
    rows=[]; known_seconds=0; seconds_complete=True; inputs=outputs=0; usage_complete=True
    runtime_count=0; host_count=0; runtime_complete=True; host_complete=True
    for identity,record in unique.items():
        seconds=record.get('seconds')
        if seconds is None: seconds_complete=False
        else:
            require(type(seconds) in (float,int) and math.isfinite(seconds) and seconds>=0 and record.get('measurement_source'),
                    'COST_MEASUREMENT','Measured seconds require a nonnegative value and its source.')
            known_seconds+=seconds
        usage=record.get('actual_usage',{'status':'unknown','source':None})
        if usage.get('status')=='observed':
            require(usage.get('source') and usage.get('evidence_ref') and
                    all(type(usage.get(k)) is int and usage[k]>=0 for k in ('input_tokens','output_tokens')),
                    'COST_USAGE','Observed usage requires attributable source evidence and complete input/output totals.')
            for subset,total in (('cached_input_tokens','input_tokens'),('reasoning_tokens','output_tokens')):
                require(subset not in usage or (type(usage[subset]) is int and 0<=usage[subset]<=usage[total]),
                        'COST_USAGE','Cache/reasoning counts are subsets of their respective totals.')
            inputs+=usage['input_tokens']; outputs+=usage['output_tokens']
        else:
            require(usage.get('status')=='unknown','COST_USAGE','Usage is observed or unknown; estimates are separate.')
            usage_complete=False
        for field in ('runtime_invocations','host_tool_calls'):
            count=record.get(field,'unknown')
            require(count=='unknown' or (type(count) is int and count>=0),'COST_CALLS','Use measured counts or unknown.')
            if field=='runtime_invocations':
                if count=='unknown': runtime_complete=False
                else: runtime_count+=count
            elif count=='unknown': host_complete=False
            else: host_count+=count
        rows.append({k:record.get(k,'unknown') for k in ('execution_id','task_id','step_id','parent_id','agent_id','scope',
                    'ok','measurement_source','seconds','evidence_ref','runtime_invocations','host_tool_calls','actual_usage')})
    timing={'status':'unknown','source':None}
    if milestones is not None:
        require(isinstance(milestones,dict) and milestones.get('source') and milestones.get('started_at'),
                'COST_WALL_CLOCK','Wall-clock milestones require their own source and start time.')
        def timestamp(value):
            try: parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
            except (ValueError,TypeError,AttributeError):
                require(False,'COST_WALL_CLOCK','Use ISO timestamps with timezones.')
            require(parsed.tzinfo is not None,'COST_WALL_CLOCK','Milestones require timezone offsets.')
            return parsed
        start=timestamp(milestones['started_at']); timing={'source':milestones['source']}
        for name in ('first_useful_feedback','save_confirmation','task_completion'):
            value=milestones.get(name+'_at')
            elapsed=(timestamp(value)-start).total_seconds() if value else 'unknown'
            require(elapsed=='unknown' or elapsed>=0,'COST_WALL_CLOCK','A milestone cannot precede task start.')
            timing[name+'_seconds']=elapsed
    return {'schema':'t2ag.cost-summary.v1','task_id':task_id,'write':False,'records':rows,
            'unique_executions':len(rows),'replay_copies_ignored':len(records)-len(rows),
            'execution_seconds':{'known_sum':known_seconds,'coverage':'complete' if seconds_complete else 'partial'},
            'wall_clock':timing,'runtime_invocations':{'known_count':runtime_count,'coverage':'complete' if runtime_complete else 'partial'},
            'host_tool_calls':{'known_count':host_count,'coverage':'complete' if host_complete else 'partial'},
            'actual_usage':{'status':'observed' if usage_complete and rows else 'unknown','coverage':'complete' if usage_complete and rows else 'partial',
                            'known_input_tokens':inputs,'known_output_tokens':outputs,'known_total_tokens':inputs+outputs},
            'token_estimate':token_estimate,'notes':['Execution seconds are a sum across executions/agents, not parallel wall-clock latency.',
                'Unknown measurements are excluded from known subtotals, never treated as zero actual usage.',
                'Cached input and reasoning are subsets and are not added twice. Estimates never become campaign observations.']}
