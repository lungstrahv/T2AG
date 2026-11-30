"""Subprocess entry point for recording actual unittest outcomes."""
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
    sys.exit(_run(*sys.argv[1:]))
