"""Write GAMA-L programs with a model, check them, and keep the evidence.

    python3 tools/agentwrite.py --model claude --task tasks/01_invoice.md --out /tmp/aw --attempts 3

For each task the harness:

1. sends the authoring guide + the task to a model CLI (`claude -p` or `codex exec`),
2. takes the first fenced block as the candidate program,
3. runs `gamal2.py check --json-errors` on it,
4. on failure, sends the diagnostics back and tries again (up to --attempts),
5. on success, writes `<task>.gm` with a provenance header and appends one JSON line to `log.jsonl`.

It never edits the program by hand: if the model cannot make it check, the task is recorded as
failed. The evidence is the log, not the prose.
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


def _guide() -> str:
    try:
        return GUIDE.read_text(encoding="utf-8")
    except OSError:
        return ""


def _prompt(task: str, attempt: int, diagnostics: str | None) -> str:
    parts = [
        "You are writing a GAMA-L 2.4 program. The authoring guide follows.",
        _guide()[:6000],
        "\n# Task\n" + task.strip(),
        "\nRules: reply with exactly one fenced ```gama block and nothing else. "
        "The program must pass `gama-l check`. No network, no model endpoint, no shell.",
    ]
    if diagnostics:
        parts.append("\n# The previous attempt failed the checker\n" + diagnostics[:2000]
                     + "\nFix it and reply with the whole program again.")
    return "\n".join(parts)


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
    if not blocks:
        return None
    return blocks[0].strip() + "\n"


def _check(source: str) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "candidate.gm"
        path.write_text(source, encoding="utf-8")
        env = dict(os.environ, PYTHONPATH=str(V2))
        done = subprocess.run([sys.executable, str(V2 / "gamal2.py"), "check", str(path),
                               "--json-errors"], capture_output=True, text=True, env=env,
                              timeout=120)
        try:
            return json.loads(done.stdout or "{}")
        except ValueError:
            return {"ok": False, "errors": [{"code": "E_HARNESS", "message": done.stderr[:300]}]}


def run_task(model: str, task_path: Path, out_dir: Path, attempts: int) -> dict:
    task = task_path.read_text(encoding="utf-8")
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "log.jsonl"
    diagnostics = None
    first_error = None
    for attempt in range(1, attempts + 1):
        prompt = _prompt(task, attempt, diagnostics)
        text = _call_model(model, prompt)
        source = _extract(text)
        if source is None:
            diagnostics = "no fenced code block was found; reply with one ```gama block"
            continue
        result = _check(source)
        if result.get("ok"):
            header = ("# written by %s (%s) on %s, task %s, attempt %d of %d\n"
                      "# prompt_sha256 %s\n\n" % (
                          model, CLAUDE_MODEL if model == "claude" else "codex-cli",
                          datetime.date.today().isoformat(), task_path.stem, attempt, attempts,
                          hashlib.sha256(task.encode()).hexdigest()[:16]))
            target = out_dir / (task_path.stem + ".gm")
            target.write_text(header + source, encoding="utf-8")
            record = {"model": model, "task": task_path.stem, "ok": True, "attempts": attempt,
                      "first_error": first_error, "file": str(target.name),
                      "sha256": hashlib.sha256(source.encode()).hexdigest()}
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            return record
        errors = result.get("errors") or []
        diagnostics = "\n".join("%s: %s (line %s)" % (e.get("code"), e.get("message"),
                                                      e.get("line")) for e in errors)
        if first_error is None:
            first_error = diagnostics[:200]
    record = {"model": model, "task": task_path.stem, "ok": False, "attempts": attempts,
              "first_error": first_error}
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Write and check GAMA-L programs with a model.")
    ap.add_argument("--model", required=True, choices=["claude", "codex"])
    ap.add_argument("--task", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--attempts", type=int, default=3)
    a = ap.parse_args(argv)
    record = run_task(a.model, Path(a.task), Path(a.out), a.attempts)
    print(json.dumps(record, ensure_ascii=False))
    return 0 if record["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
