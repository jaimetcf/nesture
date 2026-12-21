# -*- coding: utf-8 -*-
import json
import os

from django.test.runner import DiscoverRunner


class SummaryTestRunner(DiscoverRunner):
    """
    Test runner that also saves result counts as JSON, so that the Gulp tasks
    can total them across runs. Set `TEST_SUMMARY_FILE` to enable this.
    """

    def run_suite(self, suite, **kwargs):
        total = suite.countTestCases()
        result = super().run_suite(suite, **kwargs)
        path = os.environ.get("TEST_SUMMARY_FILE")
        if path:
            with open(path, "w") as summary:
                json.dump(self._count(total, result), summary)
        return result

    @staticmethod
    def _count(total, result):
        # A failing subtest belongs to its test, and a test counts only once.
        failed = {
            getattr(test, "test_case", test).id()
            for test, _ in result.failures + result.errors
            # Class and module setup errors are not tests.
            if hasattr(getattr(test, "test_case", test), "_testMethodName")
        }
        failed.update(test.id() for test in result.unexpectedSuccesses)
        skipped = {
            test.id()
            for test, _ in result.skipped
            if hasattr(test, "_testMethodName") and test.id() not in failed
        }
        # Tests that never ran, for example after a setup error, did not pass.
        not_run = max(total - result.testsRun, 0)
        return {
            "total": total,
            "failed": len(failed) + not_run,
            "skipped": len(skipped),
        }
