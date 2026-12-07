"""The agent-authoring harness's own logic: extraction, retries, provenance, evidence.

The model CLI is never invoked: `agentwrite._call_model` is monkeypatched, so these
tests cover the harness's bookkeeping only (fences, check retries, the log, the header).
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, "/root/gama-lang/tools")
import agentwrite  # noqa: E402

V2 = Path("/root/gama-lang/gama-lang/v2")

GOOD = "fn main() -> Int {\n  return 1\n}\n"
BAD = "fn main() -> Int {\n  return missing\n}\n"


def _fence(body: str) -> str:
    return "Here you go:\n```gama\n" + body + "```\n"


class Harness(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.task = self.tmp / "01_invoice.md"
        self.task.write_text("Write an invoice total.\n", encoding="utf-8")
        self.out = self.tmp / "out"

    def tearDown(self):
        self._tmp.cleanup()

    def _run(self, replies, attempts=3, model="claude"):
        replies = list(replies)
        with mock.patch.object(agentwrite, "_call_model",
                               side_effect=replies) as call:
            record = agentwrite.run_task(model, self.task, self.out, attempts)
        return record, call

    def _log(self):
        lines = (self.out / "log.jsonl").read_text(encoding="utf-8").splitlines()
        return [json.loads(x) for x in lines]

    def test_a_valid_program_is_written_once_with_provenance(self):
        record, call = self._run([_fence(GOOD)])
        self.assertEqual(call.call_count, 1)
        self.assertTrue(record["ok"])
        self.assertEqual(record["attempts"], 1)
        self.assertIsNone(record["first_error"])
        target = self.out / "01_invoice.gm"
        self.assertTrue(target.is_file())
        self.assertEqual(record["file"], target.name)
        self.assertEqual(record["sha256"], hashlib.sha256(GOOD.encode()).hexdigest())
        text = target.read_text(encoding="utf-8")
        self.assertIn("claude", text)
        digest = hashlib.sha256(self.task.read_text(encoding="utf-8").encode()).hexdigest()[:16]
        self.assertIn("prompt_sha256 " + digest, text)
        self.assertEqual(len(self._log()), 1)
        self.assertTrue(self._log()[0]["ok"])

    def test_a_bad_reply_then_a_good_one_takes_two_attempts(self):
        record, call = self._run([_fence(BAD), _fence(GOOD)])
        self.assertEqual(call.call_count, 2)
        self.assertTrue(record["ok"])
        self.assertEqual(record["attempts"], 2)
        self.assertTrue(record["first_error"])
        self.assertIn("E_TYPE", record["first_error"])
        # the diagnostics of the failed attempt are sent back to the model
        second_prompt = call.call_args_list[1].args[1]
        self.assertIn("previous attempt failed", second_prompt)

    def test_three_bad_replies_fail_without_a_program(self):
        record, call = self._run([_fence(BAD)] * 3)
        self.assertEqual(call.call_count, 3)
        self.assertFalse(record["ok"])
        self.assertEqual(record["attempts"], 3)
        self.assertTrue(record["first_error"])
        self.assertEqual(list(self.out.glob("*.gm")), [])
        log = self._log()
        self.assertEqual(len(log), 1)
        self.assertFalse(log[0]["ok"])

    def test_extract_returns_none_without_a_fence(self):
        self.assertIsNone(agentwrite._extract("no code here, just prose"))

    def test_extract_takes_the_first_of_two_fences(self):
        source = agentwrite._extract(_fence(GOOD) + "\n" + _fence(BAD))
        self.assertEqual(source, GOOD)

    def test_the_provenance_header_is_a_comment_the_checker_accepts(self):
        record, _ = self._run([_fence(GOOD)])
        self.assertTrue(record["ok"])
        target = self.out / "01_invoice.gm"
        self.assertTrue(target.read_text(encoding="utf-8").startswith("#"))
        env = dict(os.environ, PYTHONPATH=str(V2))
        done = subprocess.run([sys.executable, str(V2 / "gamal2.py"), "check",
                               str(target), "--json-errors"],
                              capture_output=True, text=True, env=env, timeout=120)
        payload = json.loads(done.stdout or "{}")
        self.assertTrue(payload.get("ok"), done.stdout + done.stderr)
        self.assertEqual(done.returncode, 0)


if __name__ == "__main__":
    unittest.main()
