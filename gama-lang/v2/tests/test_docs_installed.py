"""The wheel carries the authoring documents, and the copies do not drift from the repository."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
PACKAGE = ROOT / "gama_l_docs"

PAIRS = {
    "AGENTS.md": "AGENTS.md",
    "CLAUDE.md": "CLAUDE.md",
    "skills/gama-l/SKILL.md": "skills_gama_l_SKILL.md",
    "llms.txt": "llms.txt",
    "llms-full.txt": "llms-full.txt",
    "REVIEW.md": "REVIEW.md",
    "SPEC_AGENT.md": "SPEC_AGENT.md",
}


class DocsInstalledTests(unittest.TestCase):
    def test_the_copies_match_the_repository(self):
        for source, target in PAIRS.items():
            with self.subTest(doc=source):
                self.assertTrue((PACKAGE / target).is_file(), target)
                self.assertEqual((PACKAGE / target).read_bytes(), (REPO / source).read_bytes(),
                                 "%s drifted; run tools/sync_docs.py" % target)

    def test_guide_prints_a_document(self):
        done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "guide", "agents"],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("# AGENTS.md", done.stdout)

    def test_guide_rejects_an_unknown_name(self):
        done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "guide", "nope"],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 2)
        self.assertIn("unknown document", done.stderr)


if __name__ == "__main__":
    unittest.main()
