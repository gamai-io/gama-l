"""requires/ensures contracts and the token-lean forms an agent writes."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gamal2  # noqa: E402


def _run(args, cwd):
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    return subprocess.run([sys.executable, str(ROOT / "gamal2.py")] + args, env=env,
                          capture_output=True, text=True, timeout=120, cwd=str(cwd))


class ContractTests(unittest.TestCase):
    SRC = ('fn withdraw(b: Decimal, a: Decimal) -> Decimal\n'
           '  requires a > 0\n'
           '  ensures result >= 0\n'
           '{\n'
           '  return b - a\n'
           '}\n')

    def _run_src(self, body):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text(body)
            return _run(["run", str(path)], tmp)

    def test_a_satisfied_contract_passes(self):
        done = self._run_src(self.SRC + "print withdraw(100.0, 40.0)\n")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "60.0")

    def test_a_broken_requires_stops_the_call(self):
        done = self._run_src(self.SRC + "print withdraw(100.0, -5.0)\n")
        self.assertEqual(done.returncode, 1)
        self.assertIn("requires clause failed", done.stderr)

    def test_a_broken_ensures_stops_the_call(self):
        done = self._run_src(self.SRC + "print withdraw(100.0, 150.0)\n")
        self.assertEqual(done.returncode, 1)
        self.assertIn("ensures clause failed", done.stderr)


class LeanSyntaxTests(unittest.TestCase):
    def test_a_declaration_without_let(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text("n: Int = 21\nprint n * 2\n")
            done = _run(["run", str(path)], tmp)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.strip(), "42")

    def test_a_one_line_function(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text("fn double(x: Int) -> Int = x * 2\nprint double(21)\n")
            done = _run(["run", str(path)], tmp)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.strip(), "42")

    def test_lexer_counts_fewer_tokens_for_the_lean_form(self):
        long_form = "let x: Int = 1\nfn double(n: Int) -> Int {\n  return n * 2\n}\n"
        lean_form = "x: Int = 1\nfn double(n: Int) -> Int = n * 2\n"
        count = lambda src: len([t for t in gamal2.lex(src) if t.kind != "NL"])  # noqa: E731
        self.assertLess(count(lean_form), count(long_form))


class GenerationTests(unittest.TestCase):
    SCHEMA = {"title": "Ticket", "properties": {
        "id": {"type": "string"}, "amount": {"type": "number"}}}

    def test_full_generation_produces_a_program_that_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "s.json"
            spec.write_text(json.dumps(self.SCHEMA))
            out = Path(tmp) / "app.gm"
            made = _run(["new", "--schema", str(spec), "--full", "--out", str(out)], tmp)
            self.assertEqual(made.returncode, 0, made.stderr)
            text = out.read_text()
            self.assertIn("prove doc.posted", text)
            self.assertIn("verify doc.posted", text)
            check = _run(["check", str(out), "--json-errors"], tmp)
            self.assertEqual(check.returncode, 0, check.stdout + check.stderr)


if __name__ == "__main__":
    unittest.main()
