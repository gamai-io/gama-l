"""The commands an agent uses to write GAMA-L: JSON diagnostics, the schema, skeleton generation."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(args, cwd=None):
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    return subprocess.run([sys.executable, str(ROOT / "gamal2.py")] + args, env=env,
                          capture_output=True, text=True, timeout=120, cwd=cwd or str(ROOT))


class JsonDiagnosticsTests(unittest.TestCase):
    def test_a_type_error_is_one_json_object(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.gm"
            path.write_text('let x: Int = "text"\n')
            done = _run(["check", str(path), "--json-errors"])
            self.assertEqual(done.returncode, 1)
            payload = json.loads(done.stdout)
            self.assertFalse(payload["ok"])
            err = payload["errors"][0]
            self.assertEqual(err["code"], "E_TYPE")
            self.assertEqual((err["line"], err["col"]), (1, 1))

    def test_a_syntax_error_is_E_SYNTAX(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.gm"
            path.write_text("let x = \n")
            done = _run(["check", str(path), "--json-errors"])
            self.assertEqual(done.returncode, 1)
            self.assertEqual(json.loads(done.stdout)["errors"][0]["code"], "E_SYNTAX")

    def test_a_valid_file_is_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ok.gm"
            path.write_text('let x: Int = 1\n')
            done = _run(["check", str(path), "--json-errors"])
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertTrue(json.loads(done.stdout)["ok"])


class SchemaTests(unittest.TestCase):
    def test_schema_has_the_surface(self):
        done = _run(["schema"])
        self.assertEqual(done.returncode, 0, done.stderr)
        surface = json.loads(done.stdout)
        self.assertIn("builtins", surface)
        self.assertIn("ask_json", surface["builtins"])
        self.assertTrue(any("infer" in item for item in surface["syntax"]["agent"]))
        self.assertTrue(surface["effects"])

    def test_schema_reads_one_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.gm"
            path.write_text("record Ticket {\n  id: Text,\n  amount: Decimal\n}\n"
                            "tool lookup(sku: Text) -> Decimal {\n  return 1.0\n}\n")
            done = _run(["schema", str(path)])
            self.assertEqual(done.returncode, 0, done.stderr)
            info = json.loads(done.stdout)["file"]
            self.assertEqual(info["records"][0]["name"], "Ticket")
            self.assertEqual(info["records"][0]["fields"][1]["type"], "Decimal")
            self.assertTrue(info["functions"][0]["tool"])


    def test_all_errors_reports_every_statement(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "multi.gm"
            path.write_text('let a: Int = "x"\nlet b: Bool = 1\nprint c\n')
            done = _run(["check", str(path), "--json-errors", "--all-errors"])
            self.assertEqual(done.returncode, 1)
            errors = json.loads(done.stdout)["errors"]
            self.assertEqual(len(errors), 3)
            self.assertEqual([e["line"] for e in errors], [1, 2, 3])
            self.assertTrue(all(e["code"] == "E_TYPE" for e in errors))

class SkeletonTests(unittest.TestCase):
    SCHEMA = {"title": "Invoice", "properties": {
        "id": {"type": "string"}, "amount": {"type": "number"}, "paid": {"type": "boolean"}}}

    def test_new_generates_a_file_that_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "spec.json"
            spec.write_text(json.dumps(self.SCHEMA))
            out = Path(tmp) / "app.gm"
            done = _run(["new", "--schema", str(spec), "--out", str(out)])
            self.assertEqual(done.returncode, 0, done.stderr)
            text = out.read_text()
            self.assertIn("record Invoice", text)
            self.assertIn("amount: Decimal", text)
            check = _run(["check", str(out), "--json-errors"])
            self.assertEqual(check.returncode, 0, check.stdout + check.stderr)


if __name__ == "__main__":
    unittest.main()
