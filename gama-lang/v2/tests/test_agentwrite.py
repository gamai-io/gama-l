"""The agent-authoring harness's own logic: extraction, retries, gate, provenance, log.

The model CLI is never invoked: `agentwrite._call_model` is monkeypatched, so these tests cover the
bookkeeping and the judgement (check -> run -> replay), not a real model.
"""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
import agentwrite  # noqa: E402

GOOD = 'prove doc.posted {\n  invoice: "MOCK-1",\n  total: 117.00\n}\n'
BAD = 'let x: Int = "text"\n'


def _fence(body: str) -> str:
    return "Here you go:\n```gama\n" + body + "```\n"


class Harness(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.task = self.tmp / "01_invoice.md"
        self.task.write_text("Write an invoice posting.\n", encoding="utf-8")
        self.out = self.tmp / "out"

    def tearDown(self):
        self._tmp.cleanup()

    def _run(self, replies, attempts=3, model="claude"):
        replies = list(replies)
        with mock.patch.object(agentwrite, "_call_model", side_effect=replies) as call:
            record = agentwrite.run_task(model, self.task, self.out, attempts, False, None)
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
        # the file on disk is hashed, not the source: the header is part of the evidence
        self.assertEqual(record["file_sha256"],
                         hashlib.sha256(target.read_bytes()).hexdigest())
        self.assertEqual(record["source_sha256"], hashlib.sha256(GOOD.encode()).hexdigest())
        self.assertFalse(record["zero_shot"] is False and False)  # zero_shot is True
        self.assertTrue(record["zero_shot"])

    def test_a_bad_reply_then_a_good_one_takes_two_attempts(self):
        record, call = self._run([_fence(BAD), _fence(GOOD)])
        self.assertEqual(call.call_count, 2)
        self.assertTrue(record["ok"])
        self.assertEqual(record["attempts"], 2)
        self.assertIn("E_TYPE", (record["first_error"] or ""))

    def test_three_bad_replies_fail_and_write_no_program(self):
        record, call = self._run([_fence(BAD)] * 3)
        self.assertFalse(record["ok"])
        self.assertEqual(record["attempts"], 3)
        self.assertFalse((self.out / "01_invoice.gm").exists())
        log = self._log()
        self.assertEqual(len(log), 1)
        self.assertFalse(log[0]["ok"])

    def test_extract_returns_none_without_a_fence_and_takes_the_first(self):
        self.assertIsNone(agentwrite._extract("no code here"))
        two = "```gama\nlet a = 1\n```\n```gama\nlet b = 2\n```\n"
        self.assertEqual(agentwrite._extract(two).strip(), "let a = 1")

    def test_the_header_is_a_comment_and_the_file_still_checks(self):
        record, _ = self._run([_fence(GOOD)])
        target = self.out / "01_invoice.gm"
        head = target.read_text(encoding="utf-8").splitlines()[:2]
        self.assertTrue(head[0].startswith("# written by"))
        self.assertIn("prompt_sha256", head[1])
        verdict = agentwrite._run_v2(["check", str(target), "--json-errors"], self.tmp)
        self.assertEqual(verdict.returncode, 0, verdict.stdout + verdict.stderr)

    def test_the_expected_output_is_part_of_the_gate(self):
        with mock.patch.object(agentwrite, "_call_model", side_effect=[_fence(GOOD)]):
            record = agentwrite.run_task("claude", self.task, self.out, 1, False, "never printed")
        self.assertFalse(record["ok"])
        self.assertIn("expect", record["first_error"])


if __name__ == "__main__":
    unittest.main()
