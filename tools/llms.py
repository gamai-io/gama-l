#!/usr/bin/env python3
"""Write llms.txt and llms-full.txt from the docs that actually ship.

llms.txt is the short index an agent reads first; llms-full.txt concatenates the documents a
program needs to write GAMA-L correctly. Both are generated, not hand-edited.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = [
    ("GAMA-L", "README.md"),
    ("Agent authoring guide", "AGENTS.md"),
    ("Agent layer specification", "SPEC_AGENT.md"),
    ("Reviewer commands", "REVIEW.md"),
    ("Language reference", "gama-lang/v2/README.md"),
]
DEEP = ["AGENTS.md", "SPEC_AGENT.md", "REVIEW.md"]


def main() -> int:
    lines = ["# GAMA-L", "",
             "> A small typed language that agents write and run: declared effects, capability tokens,",
             "> an optional model call, and a receipt of what actually happened.",
             "",
             "Install: `pip install gama-l`",
             "Check a file: `gama-l check file.gm --json-errors`",
             "Language surface: `gama-l schema`",
             "Skeleton from JSON schema: `gama-l new --schema spec.json --full`",
             ""]
    for title, path in INDEX:
        lines.append("- [%s](%s)" % (title, path))
    (ROOT / "llms.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    parts = []
    for path in DEEP:
        text = (ROOT / path).read_text(encoding="utf-8")
        parts.append("<!-- %s -->\n%s" % (path, text))
    (ROOT / "llms-full.txt").write_text("\n\n".join(parts), encoding="utf-8")
    print("llms.txt (%d lines), llms-full.txt (%d chars)" % (
        len(lines), (ROOT / "llms-full.txt").stat().st_size))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
