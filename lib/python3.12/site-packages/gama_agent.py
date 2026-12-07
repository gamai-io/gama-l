"""Bounded parallel task execution with deterministic accounting and a JSONL trace.

The point of this module is not "run things in threads" — every runtime can do that.
It is that every model call made through it is *counted before it happens*, every task leaves
exactly one machine-checkable trace line, and the order of results never depends on which
thread happened to finish first.

Guarantees:
* `run_parallel` returns a `ParallelOutcome` whose `results` tuple has one entry per input
  task, in input order, whatever the completion order was.
* When `trace_path` is given, exactly one JSONL line per input task is appended to it
  (including tasks that never ran because an earlier one failed).
* No worker thread is left running when `run_parallel` returns.
* `Budget.spend` is deterministic: it consults only its injected clock and its own counters,
  never wall-clock time of day, and it either commits the whole call or raises `BudgetExceeded`
  without changing the counters.

Not guaranteed:
* Already-running tasks are not interrupted when a sibling fails; their real results are kept.
* Trace lines from *other processes* appending to the same file may interleave mid-line
  (the per-line write is a single `write()` of a complete line, which is atomic on POSIX for
  reasonably short lines, but this is not a cross-process lock).
* Token usage is only accounted when the caller passes it to `Budget.spend`; `run_parallel`
  charges one call per task and does not guess response sizes.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping

__all__ = [
    "AbortedTask",
    "Budget",
    "BudgetExceeded",
    "ParallelOutcome",
    "TaskResult",
    "canonical_json",
    "result_sha256",
    "route",
    "run_parallel",
]


class BudgetExceeded(RuntimeError):
    """Raised by `Budget.spend` when the next call would pass a configured limit.

    Attributes:
        limit: "calls", "seconds" or "tokens".
        allowed: the configured ceiling.
        used: the value the call would have reached.
    """

    def __init__(self, limit: str, allowed: float, used: float) -> None:
        self.limit = limit
        self.allowed = allowed
        self.used = used
        super().__init__("%s budget exceeded: %s > %s" % (limit, used, allowed))


class Budget:
    """A counter that must be asked before every external call.

    All three limits are optional except `max_calls` and `max_seconds`, which are required
    because a budget without a call limit or a deadline is not a budget. Pass `None` for
    `max_tokens` to leave token accounting off; when it is on, callers report their own
    token counts via `spend(tokens=...)`.

    The clock is injected (`time.monotonic` by default) so tests can drive the deadline
    deterministically: the elapsed time is measured from the first `spend()` call.

    Thread-safe: all reads of the counters happen under one lock.
    """

    def __init__(
        self,
        max_calls: int,
        max_seconds: float,
        max_tokens: int | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_calls < 0:
            raise ValueError("max_calls must be >= 0, got %r" % (max_calls,))
        if max_seconds < 0:
            raise ValueError("max_seconds must be >= 0, got %r" % (max_seconds,))
        if max_tokens is not None and max_tokens < 0:
            raise ValueError("max_tokens must be >= 0 or None, got %r" % (max_tokens,))
        if not callable(clock):
            raise TypeError("clock must be callable")
        self.max_calls = int(max_calls)
        self.max_seconds = float(max_seconds)
        self.max_tokens = None if max_tokens is None else int(max_tokens)
        self._clock = clock
        self._lock = threading.Lock()
        self._calls = 0
        self._tokens = 0
        self._started: float | None = None

    # -- inspection -------------------------------------------------------------

    @property
    def calls(self) -> int:
        with self._lock:
            return self._calls

    @property
    def tokens(self) -> int:
        with self._lock:
            return self._tokens

    @property
    def remaining_calls(self) -> int:
        with self._lock:
            return self.max_calls - self._calls

    @property
    def elapsed_seconds(self) -> float:
        """Seconds since the first successful (attempted) spend; 0.0 before any."""
        with self._lock:
            if self._started is None:
                return 0.0
            return max(0.0, self._clock() - self._started)

    # -- accounting -------------------------------------------------------------

    def spend(self, tokens: int = 0) -> None:
        """Charge one call (and `tokens`) or raise `BudgetExceeded`.

        The check and the commit are one critical section: a rejected spend leaves every
        counter untouched, so a caller that catches `BudgetExceeded` sees the same state
        as before the attempt.
        """
        if tokens < 0:
            raise ValueError("tokens must be >= 0, got %r" % (tokens,))
        with self._lock:
            now = self._clock()
            if self._started is None:
                self._started = now
            elapsed = max(0.0, now - self._started)
            if self._calls + 1 > self.max_calls:
                raise BudgetExceeded("calls", self.max_calls, self._calls + 1)
            if elapsed > self.max_seconds:
                raise BudgetExceeded("seconds", self.max_seconds, elapsed)
            if self.max_tokens is not None and self._tokens + tokens > self.max_tokens:
                raise BudgetExceeded("tokens", self.max_tokens, self._tokens + tokens)
            self._calls += 1
            self._tokens += tokens


class AbortedTask(RuntimeError):
    """Recorded in place of a task that never ran because an earlier task failed.

    `cause` is the exception that triggered the abort (usually the first task error,
    sometimes a `BudgetExceeded`).
    """

    def __init__(self, cause: BaseException | None) -> None:
        self.cause = cause
        super().__init__("not started: aborted after %r" % (cause,))


@dataclass(frozen=True)
class TaskResult:
    """Outcome of one task; exactly one of `value` / `error` is meaningful."""

    index: int
    ok: bool
    value: Any = None
    error: BaseException | None = None


@dataclass(frozen=True)
class ParallelOutcome:
    """Ordered results of a `run_parallel` call.

    `first_error` is the chronologically first failure (abort cause), or `None` when every
    task succeeded. Failed entries carry the original exception; never-started entries carry
    `AbortedTask` wrapping that cause.
    """

    results: tuple[TaskResult, ...]
    first_error: BaseException | None = None

    def __len__(self) -> int:
        return len(self.results)

    def __iter__(self):
        return iter(self.results)

    def __getitem__(self, index):
        """Index into the ordered results (`outcome[0]` is the first input task)."""
        return self.results[index]

    @property
    def ok(self) -> bool:
        return all(r.ok for r in self.results)

    @property
    def values(self) -> tuple[Any, ...]:
        """Result values in input order; the entry is `None` where the task failed."""
        return tuple(r.value for r in self.results)

    @property
    def errors(self) -> tuple[TaskResult, ...]:
        return tuple(r for r in self.results if not r.ok)


def canonical_json(value: Any) -> str:
    """Canonical JSON: sorted keys, no insignificant whitespace, UTF-8 text kept as-is.

    Values JSON cannot represent are rendered with `repr`, which makes the string stable
    within one interpreter but not necessarily across Python versions.
    """
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=repr,
    )


def result_sha256(value: Any) -> str:
    """Hex sha256 of `canonical_json(value)`; `None` hashes as the text `null`."""
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


class _TraceWriter:
    """Append-only JSONL writer; one lock, one complete line per `write` call."""

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self._path = os.fspath(path)
        self._lock = threading.Lock()
        # Line buffering is not enough under threads; flush explicitly after each line.
        self._handle = open(self._path, "a", encoding="utf-8", newline="\n")

    def write(self, record: Mapping[str, Any]) -> None:
        line = json.dumps(dict(record), ensure_ascii=False, separators=(",", ":")) + "\n"
        with self._lock:
            self._handle.write(line)
            self._handle.flush()

    def close(self) -> None:
        with self._lock:
            if not self._handle.closed:
                self._handle.close()


def _trace_record(result: TaskResult, started_ms: int, ended_ms: int) -> dict[str, Any]:
    """Build one trace line. Key order is fixed so diffs stay readable."""
    if result.ok:
        error: str | None = None
        digest = result_sha256(result.value)
    else:
        error = "%s: %s" % (type(result.error).__name__, result.error)
        digest = result_sha256(None)
    return {
        "index": result.index,
        "started_ms": started_ms,
        "ended_ms": ended_ms,
        "ok": result.ok,
        "error": error,
        "result_sha256": digest,
    }


def run_parallel(
    tasks: Iterable[Callable[[], Any]],
    budget: Budget,
    max_workers: int = 4,
    trace_path: str | os.PathLike[str] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> ParallelOutcome:
    """Run zero-argument callables on a bounded thread pool.

    Each task is charged one call on `budget` *before* it starts; a `BudgetExceeded` raised
    there is recorded as that task's error and aborts the run like any other failure.

    Failure policy: the first exception (by task end time, ties broken by index) stops new
    work from being submitted, but tasks already running are allowed to finish and their
    real results are kept. Tasks that never started get an `AbortedTask` error. A failed
    task never discards a successful sibling's result.

    `started_ms` / `ended_ms` in the trace are integer milliseconds since `run_parallel`
    was entered, and `ended_ms >= started_ms >= 0` holds for every line.

    Raises `ValueError` for `max_workers < 1` and `TypeError` for a non-callable task; these
    are caller bugs and are detected before any thread starts. Trace I/O errors propagate.
    """
    if max_workers < 1:
        raise ValueError("max_workers must be >= 1, got %r" % (max_workers,))
    fns: list[Callable[[], Any]] = list(tasks)
    for index, fn in enumerate(fns):
        if not callable(fn):
            raise TypeError("task %d is not callable: %r" % (index, fn))

    run_started = clock()

    def now_ms() -> int:
        return int(round(max(0.0, clock() - run_started) * 1000.0))

    slots: list[TaskResult | None] = [None] * len(fns)
    trace = _TraceWriter(trace_path) if trace_path is not None else None
    first_error: BaseException | None = None

    def run_one(index: int, fn: Callable[[], Any]) -> tuple[TaskResult, int, int]:
        started_ms = now_ms()
        try:
            budget.spend()
            value = fn()
        except Exception as exc:  # a task failure is data, not a crash of the run
            return TaskResult(index=index, ok=False, error=exc), started_ms, now_ms()
        return TaskResult(index=index, ok=True, value=value), started_ms, now_ms()

    def record(result: TaskResult, started_ms: int, ended_ms: int) -> None:
        slots[result.index] = result
        if trace is not None:
            trace.write(_trace_record(result, started_ms, ended_ms))

    workers = max(1, min(max_workers, len(fns)))
    executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="gama-agent")
    pending = list(range(len(fns)))
    futures: dict[Future[tuple[TaskResult, int, int]], int] = {}
    aborted = False
    try:
        while pending or futures:
            while pending and not aborted and len(futures) < workers:
                index = pending.pop(0)
                futures[executor.submit(run_one, index, fns[index])] = index
            if not futures:
                break  # aborted with work still pending: nothing left to wait for
            done, _ = wait(tuple(futures), return_when=FIRST_COMPLETED)
            batch = []
            for future in done:
                index = futures.pop(future)
                try:
                    result, started_ms, ended_ms = future.result()
                except Exception as exc:  # defensive: run_one should not raise
                    result = TaskResult(index=index, ok=False, error=exc)
                    started_ms = ended_ms = now_ms()
                batch.append((ended_ms, index, result, started_ms))
            batch.sort()
            for ended_ms, _, result, started_ms in batch:
                record(result, started_ms, ended_ms)
                if not result.ok and first_error is None:
                    first_error = result.error
                    aborted = True
    finally:
        # wait=True joins every worker; cancel_futures drops the ones that never started.
        executor.shutdown(wait=True, cancel_futures=True)
        for future, index in list(futures.items()):
            if future.cancelled():
                result = TaskResult(index=index, ok=False, error=AbortedTask(first_error))
                started_ms = ended_ms = now_ms()
            else:
                try:
                    result, started_ms, ended_ms = future.result()
                except Exception as exc:  # defensive
                    result = TaskResult(index=index, ok=False, error=exc)
                    started_ms = ended_ms = now_ms()
            record(result, started_ms, ended_ms)
        futures.clear()
        for index in pending:
            if slots[index] is None:
                mark = now_ms()
                record(TaskResult(index=index, ok=False, error=AbortedTask(first_error)), mark, mark)
        if trace is not None:
            trace.close()

    ordered = tuple(slot for slot in slots if slot is not None)
    if len(ordered) != len(fns):  # pragma: no cover - internal invariant
        raise AssertionError("lost task results: %d of %d recorded" % (len(ordered), len(fns)))
    return ParallelOutcome(results=ordered, first_error=first_error)


def route(task_kind: str, table: Mapping[str, str], default: str) -> str:
    """Return `table[task_kind]` if the kind is a key, else `default`.

    Exact string keys only: no prefixes, globs, case folding or heuristics, and no
    randomness, so the same inputs always produce the same model name.
    """
    return table.get(task_kind, default)
