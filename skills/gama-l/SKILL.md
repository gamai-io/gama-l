---
name: gama-l
description: Write, check, run and verify GAMA-L (.gm) programs — typed SQL-to-receipt scripts for GAMA TRADE postings. Produces a checked .gm file plus a hash-chained receipt another process can verify offline.
---

# gama-l

## When to use

Use when the task is a `.gm` program: a business action that reads SQL, applies PDV/rounding,
optionally asks a model, executes once and leaves an audit receipt. Also use when reviewing an
existing `.gm` file, when a receipt must be verified offline, or when a JSON schema must become
a typed skeleton.

Do not use it for Python/JS code, for a web app, or as a general scripting language — it is an
interpreter over one file, not a general runtime.

## The three commands you actually need

```bash
gama-l check FILE.gm --json-errors   # static truth: one JSON object
gama-l run FILE.gm                   # execute once
gama-l receipt verify LEDGER.jsonl   # auditor's check, separate process
```

From a source checkout replace `gama-l` with `python3 gamal2.py` (the console script exists only
after `pip install gama-l`).

## Workflow

1. **schema** — learn the surface before writing anything:
   `gama-l schema` prints keywords, builtins with their effects, and type names; `gama-l schema
   FILE.gm` adds that file's `records`, `enums` and `functions`. Use it instead of guessing.
2. **new** — if the source is a JSON schema:
   `gama-l new --schema spec.json --out app.gm` writes `record X { ... }` plus
   `let doc = infer X "TODO: ..."`. The record *is* the schema; fill the prompt.
3. **check --json-errors** — never run an unchecked file:
   `{"ok": true, "file": "app.gm"}` or
   `{"ok": false, "errors": [{"code": "E_TYPE", "kind": "GamaTypeError", "message": "...",
   "line": 3, "col": 9}]}`. Codes: `E_SYNTAX` (parse **and** undeclared effects), `E_TYPE`
   (static type), `E_RUNTIME` (only when passed to `run`).
4. **run** — prints program output; every `verify` prints `{"ok": ..., "expected": ...,
   "errors": []}`. A failed verify makes the command exit 1.
5. **prove** — the receipt is the deliverable:
   `prove invoice.posted = { konto: "211008", neto: neto, pdv: pdv, ukupno: ukupno }`.
   Set `GAMA_L_PROOF_LEDGER=proofs.jsonl` to persist the chain across runs.
6. **verify** — `verify invoice.posted` inside the program, then
   `gama-l receipt verify proofs.jsonl` from a different process. `gama-l replay FILE.gm`
   proves two runs produce the same receipts (`same_receipts`, `same_trace`).

Minimal end-to-end that was checked, run and replayed in this tree:

```gama
let rows = sql("select konto, naziv, mjesto, neto from customers")
let neto = rows | filter mjesto == "Sarajevo" | sum neto
let pdv = round(neto * 0.17, 2)
record Posting { neto: Decimal, pdv: Decimal, ukupno: Decimal }
prove invoice.posted = Posting { neto: neto, pdv: pdv, ukupno: neto + pdv }
print neto + pdv
verify invoice.posted
```

## Failure modes, with the exact code

| symptom | code / message | fix |
|---|---|---|
| `function f uses undeclared effects: sql.read` | `E_SYNTAX` (`GamaEffectError`) | add `effects { sql.read }` to the `fn` header |
| `infer: unknown record X` | `E_TYPE` (`GamaTypeError`) | declare `record X { ... }` first |
| `expected {, got 'print'` | `E_SYNTAX` (parse) | `match` arms are `Pattern { ... }`, not `=>` |
| `expected IDENT` | `E_SYNTAX` (parse) | `prove` name is an identifier (`invoice.posted`), never a string |
| `prove: duplicate key 'x' with different value` | `E_RUNTIME` | same key must get the same value, or use a new key |
| `GAMA_L_DB only allows SELECT/WITH` | `E_RUNTIME` | use `sql_write(...)` with `GAMA_L_ALLOW_WRITE=1` + `GAMA_L_DB` |
| `no endpoint: set GAMA_L_ASK_URL` | `E_RUNTIME` | `ask_json`, `infer`, `agent` need an OpenAI-compatible URL; plain `ask` alone returns `Unavailable` |
| `guard: ... denied` / gate unavailable | `E_RUNTIME` | `agent` tool calls go through `gama-decision`; it never bypasses |
| `hash_mismatch`, rc 1 | `gama-l receipt verify` | the ledger was edited or forked; do not patch it |

## Rules for this repository

- PDV in BiH is 17%: `round(neto * 0.17, 2)`; keep the rate in the proved payload.
- Never post a mutation without the user's explicit instruction: write the `.gm`, check it, and
  report the planned receipt instead of running the posting.
- Report the command and its output (`check` JSON, `run` lines, `receipt verify` line) as proof.
  If a step was not executed, say "nije provjereno" rather than claiming it passed.
