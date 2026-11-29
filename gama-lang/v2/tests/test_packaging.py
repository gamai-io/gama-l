"""The wheel must ship the examples, or the README's first command fails on a fresh install."""
from __future__ import annotations

import pathlib
import unittest


class Examples(unittest.TestCase):
    def test_the_package_carries_the_examples(self):
        import gama_l_examples
        directory = gama_l_examples.directory()
        examples = sorted(directory.glob("*.gm"))
        self.assertGreaterEqual(len(examples), 10, examples)
        self.assertTrue((directory / "hello.gm").exists())

    def test_the_doctor_finds_them_without_a_source_tree(self):
        import gama_doctor
        found = gama_doctor._examples_dir(pathlib.Path("/nonexistent"))
        self.assertTrue(any(found.glob("*.gm")))


if __name__ == "__main__":
    unittest.main()
