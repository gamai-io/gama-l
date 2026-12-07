"""Model calls are recorded once and replayed from a bundle, and a bad bundle fails closed."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_ask
import gama_replay_io as replay

HELLO_SHA = "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"


def _entry(prompt="hello", answer="42", kind="ask"):
    return {"kind": kind, "prompt_sha256": replay.prompt_sha256(prompt),
            "response_sha256": replay.response_sha256(answer), "response": answer}


class ReplayIOTests(unittest.TestCase):
    def setUp(self):
        # No test may reach the network: live calls are always patched, replay must not call.
        patcher = mock.patch.object(gama_ask, "ask", side_effect=AssertionError("network used"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self._mode = os.environ.pop(replay.MODE_ENV, None)
        self.addCleanup(self._restore_mode)

    def _restore_mode(self):
        os.environ.pop(replay.MODE_ENV, None)
        if self._mode is not None:
            os.environ[replay.MODE_ENV] = self._mode

    # ------------------------------------------------------------------ live

    def test_live_returns_the_call_dict_and_records_it(self):
        answer = {"model": "fake", "prompt_hash": HELLO_SHA, "answer": "42", "ok": True}
        store = replay.Store()
        with mock.patch.object(gama_ask, "ask", return_value=answer) as asked:
            got = replay.ask_replayable("hello", model="m", store=store, mode="live")
        self.assertEqual(got, answer)
        asked.assert_called_once_with("hello", model="m")
        self.assertEqual(len(store), 1)
        entry = store.find(HELLO_SHA, "ask")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["response"], "42")
        self.assertEqual(entry["response_sha256"], replay.response_sha256("42"))
        self.assertEqual(entry["kind"], "ask")

    def test_a_failed_live_call_is_not_recorded(self):
        answer = {"model": "mock", "prompt_hash": HELLO_SHA, "answer": "Unavailable",
                  "ok": False, "error": "no endpoint"}
        store = replay.Store()
        with mock.patch.object(gama_ask, "ask", return_value=answer):
            got = replay.ask_replayable("hello", store=store, mode="live")
        self.assertEqual(got, answer)
        self.assertEqual(len(store), 0)

    # ------------------------------------------------------------------ replay

    def test_replay_returns_the_recorded_answer(self):
        store = replay.Store([_entry()])
        got = replay.ask_replayable("hello", store=store, mode="replay")
        self.assertEqual(got["answer"], "42")
        self.assertEqual(got["prompt_hash"], HELLO_SHA)
        self.assertIs(got["ok"], True)
        self.assertIs(got["replayed"], True)

    def test_missing_prompt_raises_replay_miss(self):
        with self.assertRaises(replay.ReplayMiss):
            replay.ask_replayable("unknown", store=replay.Store([_entry()]), mode="replay")

    def test_replay_without_a_store_raises_replay_miss(self):
        with self.assertRaises(replay.ReplayMiss):
            replay.ask_replayable("hello", mode="replay")

    def test_a_different_kind_is_a_miss(self):
        store = replay.Store([_entry(kind="infer")])
        with self.assertRaises(replay.ReplayMiss):
            replay.ask_replayable("hello", store=store, mode="replay")

    def test_tampered_response_in_memory_fails(self):
        store = replay.Store([_entry()])
        store.find(HELLO_SHA, "ask")["response"] = "999"
        with self.assertRaises(replay.ReplayIntegrityError):
            replay.ask_replayable("hello", store=store, mode="replay")

    def test_tampered_bundle_on_disk_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bundle.jsonl")
            replay.Store([_entry()]).save(path)
            text = Path(path).read_text(encoding="utf-8")
            Path(path).write_text(text.replace('"response":"42"', '"response":"999"'),
                                  encoding="utf-8")
            store = replay.Store.load(path)
            with self.assertRaises(replay.ReplayIntegrityError):
                replay.ask_replayable("hello", store=store, mode="replay")

    # ------------------------------------------------------------------ store

    def test_store_round_trips_through_a_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bundle.jsonl")
            original = replay.Store([_entry(answer="42"), _entry(prompt="other", answer="x",
                                                                  kind="infer")])
            original.save(path)
            loaded = replay.Store.load(path)
            self.assertEqual(loaded.entries, original.entries)
            self.assertEqual(len(loaded), 2)
            self.assertEqual(loaded.find(HELLO_SHA, "ask")["response"], "42")
            self.assertIsNone(loaded.find(HELLO_SHA, "infer"))
            self.assertEqual(replay.ask_replayable("hello", store=loaded, mode="replay")["answer"],
                             "42")

    def test_record_replaces_instead_of_duplicating(self):
        store = replay.Store([_entry(answer="42")])
        store.record(_entry(answer="43"))
        self.assertEqual(len(store), 1)
        self.assertEqual(store.find(HELLO_SHA, "ask")["response"], "43")

    def test_malformed_bundle_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bundle.jsonl")
            Path(path).write_text('{"kind": "ask", "prompt_sha256": "nope"}\n', encoding="utf-8")
            with self.assertRaises(replay.ReplayIntegrityError):
                replay.Store.load(path)
            Path(path).write_text("{not json\n", encoding="utf-8")
            with self.assertRaises(replay.ReplayIntegrityError):
                replay.Store.load(path)

    # ------------------------------------------------------------------ hashing + mode

    def test_hashes_are_stable(self):
        self.assertEqual(replay.prompt_sha256("hello"), HELLO_SHA)
        self.assertEqual(replay.sha256_hex(b"hello"), HELLO_SHA)
        self.assertEqual(replay.canonical_json({"b": 1, "a": [2, 3]}), '{"a":[2,3],"b":1}')
        self.assertEqual(replay.canonical_json({"a": [2, 3], "b": 1}),
                         replay.canonical_json({"b": 1, "a": [2, 3]}))
        # UTF-8, not the locale: a string and its UTF-8 bytes hash the same on every machine.
        import hashlib
        self.assertEqual(replay.sha256_hex("ž"), replay.sha256_hex("ž".encode("utf-8")))
        self.assertEqual(replay.sha256_hex("ž"), hashlib.sha256("ž".encode("utf-8")).hexdigest())

    def test_mode_is_read_from_the_environment(self):
        os.environ[replay.MODE_ENV] = "replay"
        store = replay.Store([_entry()])
        self.assertEqual(replay.ask_replayable("hello", store=store)["answer"], "42")

        os.environ[replay.MODE_ENV] = "live"
        answer = {"model": "fake", "prompt_hash": HELLO_SHA, "answer": "fresh", "ok": True}
        store = replay.Store()
        with mock.patch.object(gama_ask, "ask", return_value=answer):
            replay.ask_replayable("hello", store=store)
        self.assertEqual(store.find(HELLO_SHA, "ask")["response"], "fresh")

    def test_unknown_mode_is_refused(self):
        with self.assertRaises(replay.ReplayError):
            replay.ask_replayable("hello", mode="pretend")


if __name__ == "__main__":
    unittest.main()
