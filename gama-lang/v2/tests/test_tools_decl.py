"""`tool` declares a named capability boundary: its schema is inspectable and its call needs a grant."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DECL = '''tool lookup_price(sku: Text) -> Decimal {
  if sku == "A" { return 199.00 }
  return 249.00
}
'''


class ToolDeclTests(unittest.TestCase):
    def _run(self, body, require: bool):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text(body)
            env = dict(os.environ, PYTHONPATH=str(ROOT),
                       GAMA_L_REQUIRE_CAPS="1" if require else "0")
            return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", str(path)],
                                  env=env, capture_output=True, text=True, timeout=120)

    def test_the_schema_is_visible(self):
        done = self._run(DECL + 'print tools()\n', require=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        schema = json.loads(done.stdout.strip())
        self.assertEqual(schema[0]["name"], "lookup_price")
        self.assertEqual(schema[0]["params"], [{"name": "sku", "type": "Text"}])
        self.assertEqual(schema[0]["capability"], "tool.lookup_price")

    def test_a_call_needs_the_grant_when_enforced(self):
        done = self._run(DECL + 'print lookup_price("A")\n', require=True)
        self.assertEqual(done.returncode, 1)
        self.assertIn("capability missing: tool.lookup_price", done.stderr)

    def test_the_grant_allows_the_call(self):
        done = self._run(DECL + 'grant tool.lookup_price\nprint lookup_price("A")\n', require=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "199.00")

    def test_without_enforcement_a_tool_is_a_normal_function(self):
        done = self._run(DECL + 'print lookup_price("B")\n', require=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "249.00")

    def test_revoke_blocks_it_again(self):
        done = self._run(DECL + 'grant tool.lookup_price\nrevoke tool.lookup_price\n'
                                'print lookup_price("A")\n', require=True)
        self.assertEqual(done.returncode, 1)
        self.assertIn("capability missing", done.stderr)


if __name__ == "__main__":
    unittest.main()
