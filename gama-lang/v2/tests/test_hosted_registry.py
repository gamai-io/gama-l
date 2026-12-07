"""`pkg fetch`: index over HTTP, semver resolution, sha256 check, safe extraction."""
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_registry


def _tar(dir_path: Path, out: Path, files: dict) -> None:
    with tarfile.open(out, "w:gz") as archive:
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))


class HostedFetchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.serve = self.dir / "serve"
        self.serve.mkdir()
        _tar(self.serve, self.serve / "geo-1.2.5.tar.gz", {"geo/geo.gm": "fn area(a: Int) -> Int { return a }\n"})
        self.sha = hashlib.sha256((self.serve / "geo-1.2.5.tar.gz").read_bytes()).hexdigest()
        index = {"version": 1, "packages": {"geo": {"versions": {
            "1.0.0": {"tarball": "geo-1.2.5.tar.gz", "sha256": self.sha},
            "1.2.5": {"tarball": "geo-1.2.5.tar.gz", "sha256": self.sha}}}}}
        (self.serve / "index.json").write_text(json.dumps(index))
        handler = partial(SimpleHTTPRequestHandler, directory=str(self.serve))
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self.httpd.server_address[1]

    def tearDown(self):
        self.httpd.shutdown()
        self.tmp.cleanup()

    def test_fetch_resolves_verifies_and_extracts(self):
        dest = self.dir / "mods"
        result = gama_registry.fetch_remote(self.url, "geo", "^1.2", str(dest))
        self.assertEqual(result["version"], "1.2.5")
        self.assertEqual(result["sha256"], self.sha)
        self.assertTrue((dest / "geo" / "geo" / "geo.gm").is_file())

    def test_a_tampered_index_is_refused(self):
        index = json.loads((self.serve / "index.json").read_text())
        index["packages"]["geo"]["versions"]["1.2.5"]["sha256"] = "0" * 64
        (self.serve / "index.json").write_text(json.dumps(index))
        with self.assertRaises(gama_registry.FetchError) as caught:
            gama_registry.fetch_remote(self.url, "geo", "^1.2", str(self.dir / "mods"))
        self.assertIn("sha256 mismatch", str(caught.exception))

    def test_no_version_matching_the_constraint(self):
        with self.assertRaises(gama_registry.RegistryError):
            gama_registry.fetch_remote(self.url, "geo", "^3", str(self.dir / "mods"))

    def test_a_path_traversal_member_is_refused(self):
        bad = self.serve / "bad.tar.gz"
        _tar(self.serve, bad, {"../escape.txt": "x"})
        digest = hashlib.sha256(bad.read_bytes()).hexdigest()
        index = json.loads((self.serve / "index.json").read_text())
        index["packages"]["geo"]["versions"]["1.2.5"] = {"tarball": "bad.tar.gz", "sha256": digest}
        (self.serve / "index.json").write_text(json.dumps(index))
        with self.assertRaises(gama_registry.FetchError) as caught:
            gama_registry.fetch_remote(self.url, "geo", "^1.2", str(self.dir / "mods"))
        self.assertIn("unsafe path", str(caught.exception))

    def test_the_cli_prints_the_result(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "pkg", "fetch", self.url,
                               "geo", "^1.2", "--dest", str(self.dir / "cli")],
                              capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["version"], "1.2.5")


if __name__ == "__main__":
    unittest.main()
