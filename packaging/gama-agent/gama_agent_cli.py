"""`gama-agent` — the guarded stack in one install: gama-l plus the decision gate.

    gama-agent doctor     # what is installed, what is missing, what the gate answers
    gama-agent run f.gm   # the normal language runner
"""
from __future__ import annotations

import os
import sys


def _line(name, ok, detail=""):
    print("  [%s] %-18s %s" % ("ok" if ok else "!!", name, detail))
    return ok


def doctor(argv=None) -> int:
    checks = []
    try:
        from importlib.metadata import version
        checks.append(_line("gama-l", True, version("gama-l")))
    except Exception as exc:
        checks.append(_line("gama-l", False, str(exc)[:60]))
    try:
        from importlib.metadata import version
        checks.append(_line("gama-decision-os", True, version("gama-decision-os")))
    except Exception as exc:
        checks.append(_line("gama-decision-os", False, str(exc)[:60]))
    try:
        import gama_guard
        verdict = gama_guard.check("read_file", {"path": "/tmp/x"}, "doctor check")
        checks.append(_line("decision gate", verdict.get("decision") == "allow",
                            "%s / tier %s" % (verdict.get("decision"), verdict.get("tier"))))
    except Exception as exc:
        checks.append(_line("decision gate", False, str(exc)[:80]))
    url = (os.environ.get("GAMA_L_ASK_URL") or "").strip()
    checks.append(_line("model endpoint", bool(url), url or "not set (GAMA_L_ASK_URL)"))
    ok = all(checks)
    print("doctor: %s" % ("OK" if ok else "INCOMPLETE"))
    return 0 if ok else 1


def run(argv=None) -> int:
    import gamal2
    rest = list(argv if argv is not None else sys.argv[1:])
    return gamal2.main((rest if rest[:1] in (["--version"], ["-V"]) else ["run"] + rest))


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print("usage: gama-agent doctor | run FILE.gm [args]")
        return 0 if argv else 2
    if argv[0] == "doctor":
        return doctor(argv[1:])
    if argv[0] == "run":
        return run(argv[1:])
    print("usage: gama-agent doctor | run FILE.gm", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
