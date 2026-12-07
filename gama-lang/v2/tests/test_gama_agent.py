"""Tests for gama_agent: budget accounting, ordered parallel runs, trace, routing.

No test touches the network. Model calls are replaced by closures that return or raise
on demand; the budgets in these tests use an injected clock so the deadline is exact.
"""
import hashlib
import json
import pathlib
import re
import sys
import tempfile
import threading
import time
import unittest

CORE = pathlib.Path(__file__).resolve().parents[1]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))

import gama_agent as A  # noqa: E402

HEX64 = re.compile(r"\A[0-9a-f]{64}\Z")


def _stub(value, delay=0.0, log=None, tag=None):
    """A zero-argument callable standing in for a model call."""

    def task():
        if delay:
            time.sleep(delay)
        if log is not None:
            log.append(tag if tag is not None else value)
        return value

    return task


def _boom(exc=None):
    def task():
        raise exc if exc is not None else RuntimeError("model exploded")

    return task


def _budget(calls=10 ** 6, seconds=10 ** 6, tokens=None):
    """A budget that will not run out; the clock is frozen to keep accounting exact."""
    return A.Budget(max_calls=calls, max_seconds=seconds, max_tokens=tokens,
                    clock=lambda: 100.0)


def _read_trace(path):
    lines = pathlib.Path(path).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


class BudgetCallsTest(unittest.TestCase):
    def test_raises_on_the_call_after_the_limit(self):
        budget = _budget(calls=3)
        for _ in range(3):
            budget.spend()
        with self.assertRaises(A.BudgetExceeded) as caught:
            budget.spend()
        self.assertEqual(caught.exception.limit, "calls")
        self.assertEqual(budget.calls, 3)
        self.assertEqual(budget.remaining_calls, 0)

    def test_zero_calls_raises_immediately(self):
        budget = _budget(calls=0)
        with self.assertRaises(A.BudgetExceeded):
            budget.spend()
        self.assertEqual(budget.calls, 0)

    def test_rejected_spend_leaves_counters_untouched(self):
        budget = A.Budget(max_calls=2, max_seconds=10 ** 6, max_tokens=100,
                          clock=lambda: 0.0)
        budget.spend(tokens=80)
        with self.assertRaises(A.BudgetExceeded) as caught:
            budget.spend(tokens=30)
        self.assertEqual(caught.exception.limit, "tokens")
        self.assertEqual(budget.calls, 1)
        self.assertEqual(budget.tokens, 80)
        budget.spend(tokens=20)  # exactly at the ceiling: allowed
        self.assertEqual((budget.calls, budget.tokens), (2, 100))


class BudgetClockTest(unittest.TestCase):
    def test_deadline_uses_the_injected_clock_only(self):
        ticks = iter([10.0, 10.0, 10.5, 12.0])
        budget = A.Budget(max_calls=10, max_seconds=1.0, clock=lambda: next(ticks))
        budget.spend()   # starts the deadline at 10.0
        budget.spend()   # elapsed 0.0
        budget.spend()   # elapsed 0.5
        with self.assertRaises(A.BudgetExceeded) as caught:
            budget.spend()  # elapsed 2.0 > 1.0
        self.assertEqual(caught.exception.limit, "seconds")
        self.assertEqual(budget.calls, 3)

    def test_elapsed_is_measured_from_first_spend(self):
        now = [5.0]
        budget = A.Budget(max_calls=10, max_seconds=100.0, clock=lambda: now[0])
        self.assertEqual(budget.elapsed_seconds, 0.0)  # nothing spent yet
        budget.spend()   # deadline starts at 5.0
        now[0] = 8.0
        self.assertAlmostEqual(budget.elapsed_seconds, 3.0)


class BudgetInRunTest(unittest.TestCase):
    def test_parallel_run_stops_at_the_call_limit(self):
        budget = _budget(calls=2)
        outcome = A.run_parallel([_stub(i) for i in range(4)], budget, max_workers=4)
        self.assertEqual(len(outcome), 4)
        self.assertEqual(budget.calls, 2)
        self.assertEqual(sum(1 for r in outcome if r.ok), 2)
        self.assertFalse(outcome.ok)
        self.assertIsInstance(outcome.first_error, A.BudgetExceeded)
        for result in outcome:
            if not result.ok:
                self.assertIsInstance(result.error, (A.BudgetExceeded, A.AbortedTask))


class RunParallelOrderTest(unittest.TestCase):
    def test_results_follow_input_order_not_completion_order(self):
        budget = _budget()
        # Deliberately inverted delays: index 0 finishes last.
        tasks = [_stub("zero", delay=0.06), _stub("one", delay=0.01),
                 _stub("two", delay=0.03)]
        outcome = A.run_parallel(tasks, budget, max_workers=3)
        self.assertTrue(outcome.ok)
        self.assertEqual(outcome.values, ("zero", "one", "two"))
        self.assertEqual([r.index for r in outcome], [0, 1, 2])
        self.assertEqual(len(outcome), 3)

    def test_failure_keeps_successful_siblings(self):
        budget = _budget()
        # Both neighbours must have started before the raiser goes off, so the
        # "already running tasks finish" rule is what preserves their results.
        tasks = [_stub("left", delay=0.02), _stub("right", delay=0.02),
                 _boom(ValueError("bad model")), _stub("last", delay=0.02)]
        outcome = A.run_parallel(tasks, budget, max_workers=4)
        self.assertEqual(['ok' if r.ok else 'err' for r in outcome],
                         ['ok', 'ok', 'err', 'ok'])
        self.assertEqual(outcome.values[0], "left")
        self.assertEqual(outcome.values[1], "right")
        self.assertIsNone(outcome.values[2])
        self.assertEqual(outcome.values[3], "last")
        self.assertIsInstance(outcome[2].error, ValueError)
        self.assertEqual(str(outcome.first_error), "bad model")
        self.assertEqual(len(outcome.errors), 1)

    def test_single_worker_does_not_start_work_after_a_failure(self):
        budget = _budget()
        ran = []
        tasks = [_boom(RuntimeError("first")), _stub("never-1", log=ran),
                 _stub("never-2", log=ran)]
        outcome = A.run_parallel(tasks, budget, max_workers=1)
        self.assertEqual(ran, [])
        self.assertEqual(budget.calls, 1)
        self.assertIsInstance(outcome[1].error, A.AbortedTask)
        self.assertIsInstance(outcome[2].error, A.AbortedTask)
        self.assertIs(outcome[1].error.cause, outcome.first_error)

    def test_no_worker_threads_are_left_behind(self):
        budget = _budget()
        before = threading.active_count()
        A.run_parallel([_stub(i, delay=0.01) for i in range(4)], budget, max_workers=2)
        self.assertLessEqual(threading.active_count(), before)


class TraceTest(unittest.TestCase):
    def test_one_line_per_task_with_canonical_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace_path = pathlib.Path(tmp) / "trace.jsonl"
            payloads = [{"b": 1, "a": [1, 2]}, "tekst-čšž", [3, 2, 1]]
            outcome = A.run_parallel([_stub(p) for p in payloads], _budget(),
                                     max_workers=3, trace_path=trace_path)
            self.assertTrue(outcome.ok)
            rows = _read_trace(trace_path)
            self.assertEqual(len(rows), 3)
            self.assertEqual([row["index"] for row in rows], [0, 1, 2])
            expected_keys = {"index", "started_ms", "ended_ms", "ok", "error",
                             "result_sha256"}
            for row in rows:
                self.assertEqual(set(row), expected_keys)
                self.assertTrue(row["ok"])
                self.assertIsNone(row["error"])
                self.assertRegex(row["result_sha256"], HEX64)
                self.assertGreaterEqual(row["started_ms"], 0)
                self.assertGreaterEqual(row["ended_ms"], row["started_ms"])
                canonical = json.dumps(payloads[row["index"]], sort_keys=True,
                                       separators=(",", ":"), ensure_ascii=False)
                self.assertEqual(row["result_sha256"],
                                 hashlib.sha256(canonical.encode("utf-8")).hexdigest())

    def test_failure_line_has_error_and_null_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace_path = pathlib.Path(tmp) / "trace.jsonl"
            outcome = A.run_parallel([_stub("fine"), _boom(ValueError("nope"))],
                                     _budget(), max_workers=2, trace_path=trace_path)
            self.assertFalse(outcome.ok)
            rows = {row["index"]: row for row in _read_trace(trace_path)}
            self.assertEqual(len(rows), 2)
            self.assertTrue(rows[0]["ok"])
            self.assertFalse(rows[1]["ok"])
            self.assertIn("nope", rows[1]["error"])
            self.assertEqual(rows[1]["result_sha256"],
                             hashlib.sha256(b"null").hexdigest())
            self.assertRegex(rows[1]["result_sha256"], HEX64)

    def test_aborted_tasks_still_get_a_line_and_append_accumulates(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace_path = pathlib.Path(tmp) / "trace.jsonl"
            A.run_parallel([_boom(RuntimeError("stop"))] + [_stub(i) for i in range(2)],
                           _budget(), max_workers=1, trace_path=trace_path)
            self.assertEqual(len(_read_trace(trace_path)), 3)
            A.run_parallel([_stub("again")], _budget(), trace_path=trace_path)
            self.assertEqual(len(_read_trace(trace_path)), 4)  # appended, not truncated

    def test_without_trace_path_nothing_is_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(list(pathlib.Path(tmp).iterdir()), [])
            A.run_parallel([_stub(1)], _budget())
            self.assertEqual(list(pathlib.Path(tmp).iterdir()), [])


class RouteTest(unittest.TestCase):
    TABLE = {"code": "deepseek-coder", "summarize": "deepseek-chat"}

    def test_known_kind_maps_through(self):
        self.assertEqual(A.route("code", self.TABLE, "fallback"), "deepseek-coder")

    def test_unknown_kind_falls_back(self):
        self.assertEqual(A.route("translate", self.TABLE, "fallback"), "fallback")
        self.assertEqual(A.route("code ", self.TABLE, "fallback"), "fallback")
        self.assertEqual(A.route("", self.TABLE, "fallback"), "fallback")

    def test_empty_table_and_determinism(self):
        self.assertEqual(A.route("code", {}, "fallback"), "fallback")
        table = {"x": "m"}
        self.assertEqual([A.route("x", table, "d") for _ in range(5)], ["m"] * 5)
        self.assertEqual([A.route("y", table, "d") for _ in range(5)], ["d"] * 5)


if __name__ == "__main__":
    unittest.main()
