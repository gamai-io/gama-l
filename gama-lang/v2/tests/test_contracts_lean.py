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


class ContractStaticCheckTests(unittest.TestCase):
    """``check`` verifies contracts are Bool and name only params/result."""

    SRC = ('fn withdraw(b: Decimal, a: Decimal) -> Decimal\n'
           '  requires a > unknown_cap\n'
           '{\n'
           '  return b - a\n'
           '}\n')

    def _check(self, body):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text(body)
            return _run(["check", str(path), "--json-errors"], tmp)

    def test_an_unknown_name_in_a_contract_is_E_CONTRACT(self):
        done = self._check(self.SRC)
        self.assertEqual(done.returncode, 1)
        payload = json.loads(done.stdout)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["errors"][0]["code"], "E_CONTRACT")
        self.assertIn("unknown variable unknown_cap",
                      payload["errors"][0]["message"])

    def test_a_non_bool_contract_is_E_CONTRACT(self):
        done = self._check('fn d(x: Int) -> Int\n  requires x + 1\n{\n'
                           '  return x\n}\n')
        self.assertEqual(done.returncode, 1)
        payload = json.loads(done.stdout)
        self.assertEqual(payload["errors"][0]["code"], "E_CONTRACT")
        self.assertIn("must be Bool", payload["errors"][0]["message"])

    def test_result_is_not_visible_inside_requires(self):
        done = self._check('fn d(x: Int) -> Int\n  requires result > 0\n{\n'
                           '  return x\n}\n')
        self.assertEqual(done.returncode, 1)
        self.assertEqual(json.loads(done.stdout)["errors"][0]["code"],
                         "E_CONTRACT")

    def test_a_well_typed_contract_still_checks(self):
        done = self._check('fn d(x: Int) -> Int\n  requires x >= 0\n'
                           '  ensures result > x\n{\n  return x + 1\n}\n')
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


class BareDeclarationTests(unittest.TestCase):
    """``x = 1`` declares when unbound; later ``x = 2`` assigns."""

    def test_bare_declaration_then_reassignment(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text("x = 1\nx = x + 41\nprint x\n")
            done = _run(["run", str(path)], tmp)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.strip(), "42")

    def test_bare_declaration_inside_a_function_stays_local(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text("fn f() -> Int {\n  y = 5\n  return y\n}\n"
                            "print f()\nprint y\n")
            done = _run(["run", str(path)], tmp)
            self.assertEqual(done.returncode, 1)
            self.assertIn("unknown variable y", done.stderr)

    def test_bare_declaration_formats_as_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text("x = 1\nprint x\n")
            done = _run(["fmt", str(path)], tmp)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("x = 1", done.stdout)
            self.assertNotIn(":=", done.stdout)

    def test_bare_declaration_runs_on_the_ir_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text("x = 1\ny = x + 41\nprint y\n")
            done = _run(["ir", "run", str(path)], tmp)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.strip(), "42")


class TokenEconomyTests(unittest.TestCase):
    PROG = "x = 1\ny = x + 2\nprint x + y\n"
    LONG = "let x: Int = 1\nlet y: Int = x + 2\nprint x + y\n"
    TYPED = "x: Int = 1\ny: Int = x + 2\nprint x + y\n"

    @staticmethod
    def _count(src):
        return len([t for t in gamal2.lex(src) if t.kind != "NL"])

    def test_the_bare_form_is_the_leanest(self):
        self.assertEqual(self._count(self.LONG), 19)
        self.assertEqual(self._count(self.TYPED), 17)
        self.assertEqual(self._count(self.PROG), 13)
        self.assertLess(self._count(self.PROG), self._count(self.TYPED))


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


class FormatterContractTests(unittest.TestCase):
    SRC = ("fn f(x: Int) -> Int\n  requires x > 0\n  ensures result >= x\n{\n"
           "  return x\n}\n")

    def test_fmt_keeps_the_contracts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text(self.SRC)
            first = _run(["fmt", str(path)], tmp)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertIn("requires x > 0", first.stdout)
            self.assertIn("ensures result >= x", first.stdout)
            path.write_text(first.stdout)
            second = _run(["fmt", "--check", str(path)], tmp)
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)


class StaticContractTests(unittest.TestCase):
    def test_a_malformed_requires_is_E_CONTRACT(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text("fn f(x: Int) -> Int\n  requires x + 1\n{\n  return x\n}\n")
            done = _run(["check", str(path), "--json-errors"], tmp)
            self.assertEqual(done.returncode, 1)
            self.assertEqual(json.loads(done.stdout)["errors"][0]["code"], "E_CONTRACT")

    def test_result_is_only_allowed_in_ensures(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text("fn f(x: Int) -> Int\n  requires result > 0\n{\n  return x\n}\n")
            done = _run(["check", str(path), "--json-errors"], tmp)
            self.assertEqual(done.returncode, 1)
            self.assertIn("E_CONTRACT", done.stdout)

if __name__ == "__main__":
    unittest.main()
