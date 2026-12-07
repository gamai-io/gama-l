# GAMA-A — specification of what the experiment actually implements

Status: shipped in **gama-l 2.1.0** as an optional layer; the core language (types, effects,
`prove`/`verify`, receipts) is unchanged. The decision gate needs `gama-decision`; without it the
agent loop refuses rather than bypasses. Everything else has no new dependency. Every claim here has a test in
`gama-lang/v2/tests/`; the file name is given next to the feature.

A program is still one `.gm` file run with `gama-l run file.gm`. The base language — types, records, effects, `match`, `sql`, `prove`/
`verify`, receipts, `replay` — is the one described in `gama-lang/v2/CONFORMANCE.md` and is not repeated.

---

## 1. `ask_json(prompt, schema)` — structured inference

```
let inv = ask_json("invoice text", {invoice: "text", net: "number"})
```

**Checker.** The call has type `Json`; the schema argument must be a record literal or a JSON
string whose values are the type names `text`, `number`, `bool`, `list`, `record`. Unknown type
names are a runtime error, not silently ignored.

**Runtime.** The prompt is sent with the required field list. The answer must be a JSON object
with those keys; a `number` field may arrive as a numeric string and is accepted. On a mismatch
the call is retried **once**, then fails with the field name in the message. Nothing is coerced
silently: a string that does not parse as a number is an error.

**Trace.** one `infer` event with `schema` and `result_sha256`.
**Tests.** `tests/test_ask_json.py` (3).

## 2. `infer Record "prompt"` — the declaration is the schema

```
record Ticket { id: Text, customer: Text, amount: Decimal, urgent: Bool }
let t = infer Ticket "Invoice 2026-001, KRIVAJA METALI, 27939.60 BAM"
```

**Checker.** `Ticket` must be a declared record, otherwise this is a type error *before* any model
call. The expression's type is `Ticket`.

**Runtime.** The schema is derived from the record fields: `Text→text`, `Int/Decimal→number`,
`Bool→bool`, `List→list`, `Json→record`, any other record name → `record` (shallow). The answer is
converted to the declared types (`Decimal` from a string, `Int`, `Bool`, `Text`) and returned as a
record value, so `t.amount * 0.17` is ordinary typed arithmetic.

**Guarantee.** If the call returns, the value has the declared fields and types. It does **not**
promise the values are true.
**Tests.** `tests/test_infer_typed.py` (4).

## 3. `spawn` / `await` — bounded parallelism

```
let a = spawn ask_json("one", {x: "text"})
let b = spawn ask_json("two", {x: "text"})
print await a
print await b
```

**Runtime.** `spawn e` starts a child interpreter with a snapshot of the visible bindings, a copy
of memory, the same capability set and the **same budget counter**, and returns a handle.
`await h` joins it, re-raises its error unchanged, appends its printed output and returns its
value. The number of live spawns is capped by `GAMA_L_MAX_SPAWN` (default 8).

**Ordering.** Results come back in the order you await, not in completion order. A spawn never
awaited is joined at the end of the run (`_drain_spawns`) so its events are not lost.
**Tests.** `tests/test_trace_spawn.py` (6).

## 4. `budget N` and `calls_left()`

```
budget 2
print calls_left()        # 2
```

**Runtime.** A single thread-safe counter shared by the run and every spawned child. Each model
call (`ask`, `ask_json`, `infer`, and each step of `agent`) takes one unit *before* the request is
sent; when none is left the call fails with `budget exhausted` and nothing leaves the machine.
A negative budget is a runtime error. Without the statement, `calls_left()` returns -1 and there is
no limit.
**Tests.** `tests/test_budget.py` (7).

## 5. Trace as a value

```
print trace_len()
print trace_digest()
```

**Runtime.** Every observable step appends one event: `spawn`, `await`, `infer`, `grant`, `revoke`,
`guard`, `agent_tool`, `agent_answer`. With `GAMA_L_TRACE_FILE=path` the events are also written as
JSONL. `trace_digest()` hashes the events **without** the `ms` field, so two runs can be compared;
`trace_len()` counts what has been merged **so far** (the file after the run has the complete
sequence, including unawaited spawns).

**Ordering guarantee.** Events are ordered by the program: a child's events are buffered and merged
when it is awaited (or at the end of the run), always in call order. `gama-l replay` compares
receipts **and** traces and prints `same_trace`.
**Tests.** `tests/test_trace_spawn.py`, `tests/test_batch_tools.py`.

## 6. Routing policy

```
GAMA_L_ROUTE='{"infer": "big-model", "ask": "small-model", "default": "cheap"}'
```

**Runtime.** A pure table lookup, no heuristics: `infer`/`ask_json` use the `infer` entry,
`ask` uses `ask`, `agent` uses `agent` (falling back to `ask`), unknown kinds use `default`, and no
policy means the caller's `GAMA_L_ASK_MODEL`. `gama-ai route` prints the resolved table.
**Tests.** `tests/test_routing_caps.py` (8: four routing, four capability).

## 7. Capability tokens

```
grant model
grant tool.lookup_price
print capabilities()        # ["model", "tool.lookup_price"]
revoke model
```

**Runtime.** `grant`/`revoke` record the decision in the trace. Enforcement is opt-in: with
`GAMA_L_REQUIRE_CAPS=1`, a model call requires `model`, a declared tool requires
`tool.<name>`, and a missing grant fails **before** the work happens. Children inherit a copy of
the set.
**Tests.** `tests/test_routing_caps.py` (4 capability cases), `tests/test_tools_decl.py`.

## 8. Tools

```
tool lookup_price(sku: Text) -> Decimal { ... }
print tools()   # [{"name": ..., "params": [...], "returns": ..., "capability": "tool.lookup_price"}]
```

**Checker/Runtime.** A tool is a named function whose schema is machine-readable (`tools()`), so a
model can be given the list. A call to it is a call to the function plus the capability check in §7.
**Tests.** `tests/test_tools_decl.py` (5).

## 9. `agent("task", steps)` — the tool loop

```
grant model
grant tool.lookup_price
print agent("price of A?", 3)
```

**Protocol.** The model is instructed to reply with exactly one JSON object per turn:

```
{"tool": "lookup_price", "args": {"sku": "A"}}                 one tool
{"tools": [{"tool": ...}, {"tool": ...}]}                       several, same turn
{"answer": <string or object>}                                  finish
```

Anything else — prose, an unknown tool, `args` that are not an object, a missing argument — ends
the loop with an error (fail-closed), never a half-parsed answer. Each model turn consumes one budget
unit; the loop stops after `steps` turns with `no answer within N step(s)`.

**Guarantees.** A tool runs only after its capability check and the decision gate (§10). Results
are returned to the model in call order. Arguments are checked for presence and converted to the
declared types; they are not validated against a full JSON Schema.
**Tests.** `tests/test_agent_loop.py` (6), `tests/test_batch_tools.py` (4).

## 10. Guard — the decision gate before a tool

```
GAMA_L_GUARD=1              # default
GAMA_L_ASSUME_APPROVED=1    # treat "ask" as allowed (no human in a batch)
```

**Runtime.** Every tool call goes through `gama_decision.decision_l0.decide_tool` (the same L0 the
MCP server exposes) with the task text as context. `allow` proceeds; `deny` and `ask` refuse
(the latter unless explicitly approved); an unavailable gate is an error, never a bypass. For a
multi-tool turn the gate is checked for **all** calls first, so one denied call stops the turn
before anything runs. Each verdict is a `guard` event in the trace.
**Tests.** `tests/test_guard.py` (3).

---

## Environment variables

| variable | default | meaning |
|---|---|---|
| `GAMA_L_ASK_URL` | — | OpenAI-compatible endpoint; `https://` unless `GAMA_L_ASK_ALLOW_HTTP=1` |
| `GAMA_L_ASK_MODEL` | `deepseek-chat` | model when no routing policy matches |
| `GAMA_L_ASK_KEY` | — | bearer token |
| `GAMA_L_ROUTE` | — | routing table, inline JSON or a file path |
| `GAMA_L_REQUIRE_CAPS` | `0` | `1` enforces `grant`/`revoke` |
| `GAMA_L_GUARD` | `1` | `0` disables the decision gate (tests only) |
| `GAMA_L_ASSUME_APPROVED` | `0` | `1` turns a gate `ask` into `allow` |
| `GAMA_L_MAX_SPAWN` | `8` | concurrent spawns |
| `GAMA_L_TOOL_PARALLEL` | `0` | `1` runs a multi-tool turn in parallel (same trace digest) |
| `GAMA_L_TRACE_FILE` | — | JSONL trace path |

## What this does not do

- Not a compiler: it is an interpreter over CPython, as in GAMA-L 2.1.x.
- No deep schema validation for nested records; nested fields are typed as `record` and not
  inspected.
- The decision gate is a deterministic rule engine, not a proof; it cannot see intent.
- `ask` and `infer` are HTTP calls: no streaming, no token accounting, no local model bundling.
- Parallelism is bounded by threads in one process; there is no scheduler, no priorities, no
  cancellation of a running call.
- Nothing here has been reviewed by anyone outside this repository.
