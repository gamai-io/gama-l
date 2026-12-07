"""The 60-second demo: the offline path works with no network, the live path refuses without one."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT.parents[1] / "examples" / "agent"


@unittest.skipUnless((DEMO / "agent_offline.gm").is_file(), "examples/agent is not present")
class AgentDemoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, name, extra=None):
        ledger = self.dir / "l.jsonl"
        if ledger.exists():
            ledger.unlink()
        env = dict(os.environ, GAMA_L_PROOF_LEDGER=str(ledger),
                   GAMA_L_REQUIRE_CAPS="1", PYTHONPATH=str(ROOT),
                   GAMA_L_TRACE_FILE=str(self.dir / "t.jsonl"))
        env.update(extra or {})
        done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run",
                               str(DEMO / name)], env=env, capture_output=True, text=True,
                              timeout=120)
        return done, ledger, env

    def test_the_offline_path_runs_and_verifies(self):
        done, ledger, env = self._run("agent_offline.gm")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(ledger.exists())
        verify = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "verify",
                                 str(ledger)], env=env, capture_output=True, text=True)
        self.assertEqual(verify.returncode, 0, verify.stdout + verify.stderr)
        self.assertIn("chain intact", verify.stdout)

    def test_the_live_path_refuses_without_an_endpoint(self):
        done, _ledger, _env = self._run("agent_live.gm", {"GAMA_L_ASK_URL": ""})
        self.assertEqual(done.returncode, 1)
        self.assertIn("no endpoint", done.stderr)


if __name__ == "__main__":
    unittest.main()
