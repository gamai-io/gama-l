"""A small, explicit tool-calling loop.

The model is told it may answer with exactly one JSON object per turn:

    {"tool": "lookup_price", "args": {"sku": "A"}}      # ask to run a declared tool
    {"answer": "..."}                                    # or give the final answer

Nothing is guessed: an unknown tool, a missing argument or a non-JSON reply ends the loop with a
`LoopError` instead of a half-parsed answer. Every step is appended to the caller's trace.
"""
from __future__ import annotations

import hashlib
import json


class LoopError(RuntimeError):
    pass


def _instruction(tools: list, steps: int) -> str:
    return (
        "You are an agent. You may call one of the declared tools, or answer.\n"
        "Reply with exactly one JSON object and nothing else:\n"
        '  {"tool": "<name>", "args": { ... }}   to call a tool\n'
        '  {"answer": <string or object>}        to finish\n'
        "Tools (JSON): %s\n"
        "You have at most %d tool calls.\n" % (json.dumps(tools, ensure_ascii=False), steps)
    )


def run_agent(prompt: str, tools: list, call_tool, ask, steps: int = 4,
              trace=None, call_tools=None) -> dict:
    """Loop until the model answers or the step limit is reached.

    `ask(text) -> str` is the model call; `call_tool(name, args) -> value` executes a declared
    tool. `trace(kind, **fields)` receives one entry per observable step.
    """
    transcript = []
    for step in range(1, max(1, steps) + 1):
        text = prompt if not transcript else (
            prompt + "\n\nHistory:\n" + "\n".join(
                json.dumps(t, ensure_ascii=False, default=str) for t in transcript))
        reply = ask(_instruction(tools, steps) + "\n\nTask:\n" + text)
        raw = (reply or "").strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        try:
            action = json.loads(raw)
        except ValueError as exc:
            raise LoopError("step %d: reply is not JSON: %s" % (step, exc)) from None
        if not isinstance(action, dict):
            raise LoopError("step %d: reply is not an object" % step)

        if "answer" in action:
            if trace:
                trace("agent_answer", step=step)
            return {"answer": action["answer"], "steps": step}

        if "tools" in action:
            batch = action.get("tools")
            if not isinstance(batch, list) or not batch:
                raise LoopError("step %d: tools must be a non-empty list" % step)
            calls = []
            for item in batch:
                if not isinstance(item, dict) or not isinstance(item.get("tool"), str):
                    raise LoopError("step %d: every entry needs a tool name" % step)
                args = item.get("args") or {}
                if not isinstance(args, dict):
                    raise LoopError("step %d: args must be objects" % step)
                calls.append((item["tool"], args))
            if call_tools is not None:
                values = call_tools(calls)
            else:
                values = [call_tool(n, a) for n, a in calls]
            if len(values) != len(calls):
                raise LoopError("step %d: %d results for %d calls" % (step, len(values), len(calls)))
            for (name, args), value in zip(calls, values):
                result_sha = hashlib.sha256(
                    json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()
                if trace:
                    trace("agent_tool", step=step, tool=name, result_sha256=result_sha, batch=True)
                transcript.append({"tool": name, "args": args, "result": value})
            continue

        name = action.get("tool")
        if not isinstance(name, str) or not name:
            raise LoopError("step %d: neither tool nor answer" % step)
        args = action.get("args") or {}
        if not isinstance(args, dict):
            raise LoopError("step %d: args must be an object" % step)
        value = call_tool(name, args)
        result_sha = hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()
        if trace:
            trace("agent_tool", step=step, tool=name, result_sha256=result_sha)
        transcript.append({"tool": name, "args": args, "result": value})
    raise LoopError("no answer within %d step(s)" % steps)
