#!/usr/bin/env python3
"""Copy the repository documents into gama_l_docs/ so the wheel carries them."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "gama-lang" / "v2" / "gama_l_docs"
PAIRS = {
    "AGENTS.md": "AGENTS.md",
    "CLAUDE.md": "CLAUDE.md",
    "skills/gama-l/SKILL.md": "skills_gama_l_SKILL.md",
    "llms.txt": "llms.txt",
    "llms-full.txt": "llms-full.txt",
    "REVIEW.md": "REVIEW.md",
    "SPEC_AGENT.md": "SPEC_AGENT.md",
    "docs/verify.html": "verify.html",
    "docs/RELEASE.md": "RELEASE.md",
}


def main() -> int:
    PACKAGE.mkdir(parents=True, exist_ok=True)
    for source, target in PAIRS.items():
        data = (ROOT / source).read_bytes()
        (PACKAGE / target).write_bytes(data)
        print("%-28s -> %s" % (source, target))
    return 0


if __name__ == "__main__":
    sys.exit(main())
