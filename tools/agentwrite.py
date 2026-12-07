"""Write GAMA-L programs with a model, and prove it — zero-shot, with a semantic gate.

    python3 tools/agentwrite.py --model claude --task tasks/06_pdv_ledger.md --out /tmp/aw --expect "PDV 7124.66"

What makes the result evidence rather than a demo:

- **zero-shot by default**: the model gets a 25-line syntax card, not `AGENTS.md`. The guide is
  available with `--guide`, and every run records which was used.
- **semantic gate**: a candidate must pass `check`, `run` (exit 0) and `replay` (identical receipts
  and trace). When `--expect` is given, the stdout must contain that string.
- **tamper-evident log**: each line carries the prompt hash, the sha256 of the file as written to
  disk, the time, and the git commit of the tree that judged it.

The program is never edited by hand. A task the model cannot make pass is recorded as failed.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT / "gama-lang" / "v2"
GUIDE = ROOT / "AGENTS.md"

CLAUDE_MODEL = os.environ.get("AGENTWRITE_CLAUDE_MODEL", "claude-sonnet-4-6")

CARD = """GAMA-L 2.4 syntax card (this is the whole language surface you need):

    let x: Int = 1            # or: x = 1
    fn f(a: Int, b: Int) -> Int { return a + b }
    fn g(a: Int) -> Int = a * 2
    fn h(a: Decimal) -> Decimal
      requires a > 0
      ensures result >= 0
    { return a }
    record R { id: Text, amount: Decimal }
    enum E { A, B(Int) }
    if cond { ... } else { ... }        for x in list { ... }      while cond { ... }
    match x { 1 => "one", _ => "other" }
    print expr            # exactly one expression; use text(x) to mix
    prove name = { field: value }       verify name
    let rows = sql("select a, b from t")     # read-only, needs GAMA_L_DB
    let s = rows | filter a == 1 | sum b
    round(x, 2)  len(x)  text(x)  number(x)  upper(x)  split(s, ",")  join(l, ",")
    fn ... effects { sql.read }   (declare effects when you use sql/ask/mail/sql_write)
    ask("prompt")  infer R "prompt"  spawn expr / await handle  budget n  tool name(...) -> T { }  grant name
"""

RULES = """Reply with exactly one fenced ```gama block and nothing else.
The program must pass `gama-l check`, run to completion with exit 0, be deterministic under
`gama-l replay`, and use no network, no model endpoint, no shell."""


def _prompt(task: str, diagnostics: str | None, use_guide: bool) -> str:
    parts = ["You are writing a GAMA-L 2.4 program.", CARD]
    if use_guide:
        try:
            parts.append("Authoring guide:\n" + GUIDE.read_text(encoding="utf-8")[:6000])
        except OSError:
            pass
    parts += ["\n# Task\n" + task.strip(), RULES]
    if diagnostics:
        parts.append("\n# The previous attempt failed\n" + diagnostics[:2000]
                     + "\nFix it and reply with the whole program again.")
    return "\n\n".join(parts)


def _call_model(model: str, prompt: str, timeout: int = 240) -> str:
    if model == "claude":
        cmd = ["claude", "-p", prompt]
        env = dict(os.environ, ANTHROPIC_MODEL=CLAUDE_MODEL)
    elif model == "codex":
        cmd = ["codex", "exec", "--sandbox", "read-only", prompt]
        env = dict(os.environ)
    else:
        raise SystemExit("unknown model: %s" % model)
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    if done.returncode != 0:
        raise RuntimeError("%s exited %s: %s" % (model, done.returncode,
                                                 (done.stderr or done.stdout)[:300]))
    return done.stdout


def _extract(text: str) -> str | None:
    blocks = re.findall(r"```(?:gama|gama-l|gm)?\n(.*?)```", text, re.S)
    return (blocks[0].strip() + "\n") if blocks else None


def _run_v2(args, cwd, timeout=120):
    env = dict(os.environ, PYTHONPATH=str(V2))
    return subprocess.run([sys.executable, str(V2 / "gamal2.py")] + args, cwd=str(cwd), env=env,
                          capture_output=True, text=True, timeout=timeout)


def judge(source: str, expect: str | None) -> dict:
    """check → run → replay, in that order; return the first failure with its evidence."""
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        path = work / "candidate.gm"
        path.write_text(source, encoding="utf-8")
        check = _run_v2(["check", str(path), "--json-errors"], work)
        try:
            verdict = json.loads(check.stdout or "{}")
        except ValueError:
            verdict = {"ok": False, "errors": [{"code": "E_HARNESS", "message": check.stderr[:300]}]}
        if not verdict.get("ok"):
            return {"ok": False, "stage": "check", "detail": verdict.get("errors")}
        ledger = work / "ledger.jsonl"
        env = dict(os.environ, PYTHONPATH=str(V2), GAMA_L_PROOF_LEDGER=str(ledger))
        run = subprocess.run([sys.executable, str(V2 / "gamal2.py"), "run", str(path)],
                             cwd=str(work), env=env, capture_output=True, text=True, timeout=180)
        if run.returncode != 0:
            return {"ok": False, "stage": "run", "detail": (run.stderr or run.stdout)[:300]}
        if expect and expect not in run.stdout:
            return {"ok": False, "stage": "expect",
                    "detail": "stdout does not contain %r: %r" % (expect, run.stdout[:200])}
        replay = subprocess.run([sys.executable, str(V2 / "gamal2.py"), "replay", str(path)],
                                cwd=str(work), env=env, capture_output=True, text=True, timeout=240)
        if replay.returncode != 0:
            return {"ok": False, "stage": "replay", "detail": (replay.stdout or replay.stderr)[:300]}
        return {"ok": True, "stdout": run.stdout[:400], "expect": expect}


def run_task(model: str, task_path: Path, out_dir: Path, attempts: int,
             use_guide: bool, expect: str | None) -> dict:
    task = task_path.read_text(encoding="utf-8")
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "log.jsonl"
    diagnostics = None
    first_error = None
    for attempt in range(1, attempts + 1):
        prompt = _prompt(task, diagnostics, use_guide)
        text = _call_model(model, prompt)
        source = _extract(text)
        if source is None:
            diagnostics = "no fenced ```gama block was found"
            first_error = first_error or diagnostics
            continue
        outcome = judge(source, expect)
        if outcome["ok"]:
            header = ("# written by %s (%s) on %s, task %s, attempt %d of %d, %s\n"
                      "# prompt_sha256 %s\n\n" % (
                          model, CLAUDE_MODEL if model == "claude" else "codex-cli",
                          datetime.date.today().isoformat(), task_path.stem, attempt, attempts,
                          "zero-shot" if not use_guide else "with AGENTS.md",
                          hashlib.sha256(prompt.encode()).hexdigest()[:16]))
            target = out_dir / (task_path.stem + ".gm")
            data = (header + source).encode("utf-8")
            target.write_bytes(data)
            try:
                commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                                        capture_output=True, text=True, timeout=20).stdout.strip()
            except Exception:
                commit = "unknown"
            record = {"model": model, "task": task_path.stem, "ok": True, "attempts": attempt,
                      "zero_shot": not use_guide, "expect": expect,
                      "first_error": first_error, "file": target.name,
                      "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
                      "file_sha256": hashlib.sha256(data).hexdigest(),
                      "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                      "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                      "commit": commit}
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            return record
        diagnostics = "%s: %s" % (outcome["stage"], str(outcome["detail"])[:400])
        if first_error is None:
            first_error = diagnostics[:300]
    record = {"model": model, "task": task_path.stem, "ok": False, "attempts": attempts,
              "zero_shot": not use_guide, "expect": expect, "first_error": first_error,
              "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Write and judge GAMA-L programs with a model.")
    ap.add_argument("--model", required=True, choices=["claude", "codex"])
    ap.add_argument("--task", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--attempts", type=int, default=3)
    ap.add_argument("--expect", default=None, help="stdout must contain this string")
    ap.add_argument("--guide", action="store_true",
                    help="include AGENTS.md in the prompt (default: zero-shot syntax card)")
    a = ap.parse_args(argv)
    record = run_task(a.model, Path(a.task), Path(a.out), a.attempts, a.guide, a.expect)
    print(json.dumps(record, ensure_ascii=False))
    return 0 if record["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
