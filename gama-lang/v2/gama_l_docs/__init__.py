"""The authoring documents, shipped inside the wheel.

An agent that installs `gama-l` from PyPI otherwise gets the interpreter and no instructions.
`gama-l guide` prints these files; they are copies of the repository documents, kept in sync by
`tools/sync_docs.py` and checked by `tests/test_docs_installed.py`.
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOCUMENTS = {
    "agents": "AGENTS.md",
    "claude": "CLAUDE.md",
    "skill": "skills_gama_l_SKILL.md",
    "llms": "llms.txt",
    "llms-full": "llms-full.txt",
    "review": "REVIEW.md",
    "spec": "SPEC_AGENT.md",
}


def names():
    return sorted(DOCUMENTS)


def read(name: str) -> str:
    key = name.lower().removesuffix(".md").replace("_", "-")
    if key not in DOCUMENTS:
        raise KeyError("unknown document %r; try one of %s" % (name, ", ".join(names())))
    return (HERE / DOCUMENTS[key]).read_text(encoding="utf-8")
