"""Run the decision gate in front of a tool call.

The gate is `gama_decision.decision_l0.decide_tool` — the same deterministic L0 check the
MCP server exposes. It answers in under a millisecond and returns allow / ask / deny with a
reason and a hash.

Policy here is fail-closed: `deny` refuses, `ask` refuses unless `GAMA_L_ASSUME_APPROVED=1`
(a batch job has no human), and an unavailable gate is an error rather than a bypass.
"""
from __future__ import annotations

import os
import sys

REPO = os.environ.get("GAMA_DECISION_PATH") or ""


class GuardUnavailable(RuntimeError):
    pass


class GuardDenied(RuntimeError):
    pass


def _decide_tool():
    try:
        from gama_decision.decision_l0 import decide_tool
        return decide_tool
    except ImportError:
        if REPO and os.path.isdir(REPO) and REPO not in sys.path:
            sys.path.insert(0, REPO)
            try:
                from gama_decision.decision_l0 import decide_tool
                return decide_tool
            except ImportError:
                pass
    raise GuardUnavailable(
        "decision gate not available: pip install gama-decision-os "
        "(or set GAMA_DECISION_PATH to a source checkout)")


def check(tool: str, args: dict, user_text: str = "") -> dict:
    decide_tool = _decide_tool()
    verdict = decide_tool(str(tool), args if isinstance(args, dict) else {},
                          {"user_text": user_text})
    return {"decision": verdict.get("decision") or verdict.get("verdict"),
            "tier": verdict.get("tier"), "reason": verdict.get("reason"),
            "rule_id": verdict.get("rule_id"),
            "decision_hash": verdict.get("decision_hash")}


def require(tool: str, args: dict, user_text: str = "") -> dict:
    """Return the verdict when the call may proceed; raise otherwise."""
    verdict = check(tool, args, user_text)
    decision = (verdict.get("decision") or "").lower()
    if decision in ("allow", "ok", "permit"):
        verdict = dict(verdict)
        verdict.setdefault("approver", os.environ.get("GAMA_L_APPROVED_BY") or "")
        return verdict
    if decision in ("ask", "review", "escalate"):
        if os.environ.get("GAMA_L_ASSUME_APPROVED") == "1":
            # Proceeding under an assumption is allowed, but it must not look like an approval.
            # The receipt will say so; silence here is how a bypass becomes invisible.
            verdict = dict(verdict)
            verdict["approver"] = os.environ.get("GAMA_L_APPROVED_BY") or "unrecorded"
            verdict["assumed"] = True
            return verdict
        raise GuardDenied("guard: %s needs a human (tier %s, %s)"
                          % (tool, verdict.get("tier"), verdict.get("reason")))
    raise GuardDenied("guard: %s denied (tier %s, %s)"
                      % (tool, verdict.get("tier"), verdict.get("reason")))
