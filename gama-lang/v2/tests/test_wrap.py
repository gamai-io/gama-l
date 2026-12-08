"""Any command can leave a receipt; a refused call is refused, not logged and run anyway."""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_wrap as W

STUB = '''
import os


def decide_tool(tool, args, context=None):
    return {"decision": os.environ.get("GATE_VERDICT", "allow"), "tier": 0, "reason": "stub",
            "rule_id": "stub", "decision_hash": "deadbeef"}
'''


class WrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        package = self.dir / "gama_decision"
        package.mkdir()
        (package / "__init__.py").write_text("")
        (package / "decision_l0.py").write_text(textwrap.dedent(STUB))
        self.ledger = str(self.dir / "l.jsonl")
        self._old_path = os.environ.get("PYTHONPATH")
        self._old_gate = os.environ.get("GATE_VERDICT")
        os.environ["PYTHONPATH"] = os.pathsep.join([str(self.dir), str(ROOT)])
        sys.path.insert(0, str(self.dir))
        for name in ("gama_decision", "gama_guard"):
            sys.modules.pop(name, None)

    def tearDown(self):
        for key, value in (("PYTHONPATH", self._old_path), ("GATE_VERDICT", self._old_gate)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.tmp.cleanup()

    def test_a_command_is_run_and_recorded(self):
        result = W.wrap("echo", [sys.executable, "-c", "print('hello')"], self.ledger)
        self.assertTrue(result["ok"])
        self.assertEqual(result["stdout"].strip(), "hello")
        self.assertTrue(result["receipt"]["name"].startswith("run_echo_"))
        records = [json.loads(line) for line in Path(self.ledger).read_text().splitlines()]
        self.assertEqual(records[0]["value"]["exit"], 0)
        self.assertEqual(len(records[0]["value"]["argv_sha256"]), 64)

    def test_the_receipt_does_not_contain_the_arguments(self):
        W.wrap("echo", [sys.executable, "-c", "print('secret-value')"], self.ledger)
        text = Path(self.ledger).read_text()
        self.assertNotIn("secret-value", text)

    def test_a_non_zero_exit_is_recorded_and_reported(self):
        result = W.wrap("false", [sys.executable, "-c", "import sys; sys.exit(3)"], self.ledger)
        self.assertFalse(result["ok"])
        self.assertEqual(result["exit"], 3)
        self.assertEqual(json.loads(Path(self.ledger).read_text().splitlines()[0])["value"]["exit"], 3)

    def test_a_denied_call_never_runs(self):
        # A fake guard module, not an environment variable: this test must fail the same way on every
        # Python version, and a module in sys.modules is what `_gate` actually imports.
        import types
        fake = types.ModuleType("gama_guard")

        class GuardDenied(RuntimeError):
            pass

        class GuardUnavailable(RuntimeError):
            pass

        def require(tool, args, user_text=""):
            raise GuardDenied("guard: denied by the test")

        fake.GuardDenied = GuardDenied
        fake.GuardUnavailable = GuardUnavailable
        fake.require = require
        marker = self.dir / "ran.txt"
        sys.modules["gama_guard"] = fake
        try:
            with self.assertRaises(W.WrapError) as caught:
                W.wrap("danger", [sys.executable, "-c",
                                  "open(%r, 'w').write('x')" % str(marker)], self.ledger)
        finally:
            sys.modules.pop("gama_guard", None)
        self.assertEqual(caught.exception.code, "wrap_denied")
        self.assertFalse(marker.exists())
        self.assertFalse(Path(self.ledger).exists())

    def test_a_missing_binary_is_a_clear_error(self):
        with self.assertRaises(W.WrapError) as caught:
            W.wrap("nope", ["/definitely/not/a/binary"], self.ledger)
        self.assertEqual(caught.exception.code, "wrap_not_found")

    def test_a_timeout_is_recorded_as_124(self):
        result = W.wrap("sleep", [sys.executable, "-c", "import time; time.sleep(5)"],
                        self.ledger, timeout=0.3)
        self.assertEqual(result["exit"], 124)

    def test_the_gate_can_be_switched_off_on_purpose(self):
        os.environ["GAMA_L_WRAP_GATE"] = "0"
        try:
            result = W.wrap("echo", [sys.executable, "-c", "print('x')"], self.ledger)
        finally:
            os.environ.pop("GAMA_L_WRAP_GATE", None)
        self.assertTrue(result["ok"])
        value = json.loads(Path(self.ledger).read_text().splitlines()[0])["value"]
        self.assertEqual(value["decision"], "allow")
        self.assertIn("gate disabled", value["reason"])


class WrapCliTests(unittest.TestCase):
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, PYTHONPATH=str(ROOT), GAMA_L_WRAP_GATE="0",
                       GAMA_L_PROOF_LEDGER=str(Path(tmp) / "l.jsonl"))
            done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "run-wrap",
                                   "--tool", "echo", "--", sys.executable, "-c", "print('hi')"],
                                  env=env, capture_output=True, text=True, timeout=180)
            self.assertEqual(done.returncode, 0, done.stderr)
            body = json.loads(done.stdout)
            self.assertEqual(body["stdout"].strip(), "hi")
            checked = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "verify",
                                      str(Path(tmp) / "l.jsonl")], env=env, capture_output=True,
                                     text=True)
            self.assertEqual(checked.returncode, 0, checked.stdout)


class McpWrapTests(unittest.TestCase):
    def setUp(self):
        import gama_mcp
        self.mcp = gama_mcp
        self._old = {key: os.environ.get(key)
                     for key in ("GAMA_MCP_WRAP_ALLOW", "GAMA_L_PROOF_LEDGER", "GAMA_L_WRAP_GATE")}
        os.environ["GAMA_L_WRAP_GATE"] = "0"
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = str(Path(self.tmp.name) / "l.jsonl")
        os.environ["GAMA_L_PROOF_LEDGER"] = self.ledger
        os.environ.pop("GAMA_MCP_WRAP_ALLOW", None)

    def tearDown(self):
        for key, value in self._old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.tmp.cleanup()

    def test_the_tool_is_registered(self):
        self.assertIn("gama_wrap", self.mcp.TOOLS)

    def test_without_an_allowlist_it_refuses(self):
        result = self.mcp.call_tool("gama_wrap", {"tool": "echo", "argv": [sys.executable, "-c", "print(1)"]})
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["code"], "E_WRAP_NOT_ALLOWED")

    def test_a_binary_outside_the_allowlist_is_refused(self):
        os.environ["GAMA_MCP_WRAP_ALLOW"] = "/bin/echo"
        result = self.mcp.call_tool("gama_wrap", {"tool": "python", "argv": [sys.executable, "-c", "print(1)"]})
        self.assertEqual(result["errors"][0]["code"], "E_WRAP_NOT_ALLOWED")

    def test_an_allowed_binary_runs_and_returns_a_receipt(self):
        os.environ["GAMA_MCP_WRAP_ALLOW"] = os.path.realpath(sys.executable)
        result = self.mcp.call_tool("gama_wrap", {"tool": "python",
                                                  "argv": [sys.executable, "-c", "print(42)"]})
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["stdout"].strip(), "42")
        self.assertTrue(result["receipt"]["name"].startswith("run_python_"))

    def test_a_bad_argv_shape_is_an_input_error(self):
        os.environ["GAMA_MCP_WRAP_ALLOW"] = "/bin/echo"
        result = self.mcp.call_tool("gama_wrap", {"tool": "x", "argv": "not-a-list"})
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["code"], "E_INPUT")


if __name__ == "__main__":
    unittest.main()
