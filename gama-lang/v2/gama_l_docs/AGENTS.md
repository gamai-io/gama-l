# AGENTS.md — writing GAMA-L correctly on the first attempt

Every snippet here was checked with `python3 gamal2.py check FILE --json-errors` (and `run` where
output is quoted); anything unchecked says **nije provjereno**.

## 1. What it is — and what it is not

1. A typed **interpreter** (Python 3.10+, stdlib only): one `.gm` file reads SQL, may ask a model, runs once, emits a receipt.
2. The receipt is a hash chain (optional HMAC) verified offline by a **separate process**.
3. Types are checked statically before any statement runs; `fn` declares its effects.
4. Line-oriented syntax: no semicolons, `{ }` blocks, `match` arms are `pattern { ... }`.
5. Optional agent layer: `infer`, `ask_json`, `spawn`/`await`, `budget`, `grant`, `tool`, `agent`.
   Not a compiler, not a general runtime, not a public-key signature, not proof that values are
   true; `gama-os/` is a 93-line experiment, not an OS.

## 2. Syntax an agent needs

`let`, `fn`, `record`, `enum`, `match`:

```gama
let rate = 0.17
fn total(neto: Decimal) -> Decimal effects {} { return round(neto * (1 + rate), 2) }
record Posting { neto: Decimal, pdv: Decimal, ukupno: Decimal }
enum Status { Draft, Posted }
match Status.Draft {
  Status.Draft { print "draft" }
  _ { print "other" }
}
```
Effects — `sql`, `mail`, `ask`, `model`, `hitl`, `proof.read`, `proof.write`, `memory.read`,
`memory.write`; a `fn` body that calls one must declare it, a top-level call need not:

```gama
fn read_rows() -> Table effects { sql.read } { return sql("select konto, neto from kupdob") }
let r = read_rows()
print r | count
```
Model calls, parallelism and spend — these type-check; `ask_json`/`infer` need `GAMA_L_ASK_URL`
(plain `ask` returns `Unavailable` without it):

```gama
let answer = ask("what is the price of sku A?")
record Ticket { id: Text, customer: Text, amount: Decimal, urgent: Bool }
let t = infer Ticket "Invoice 2026-001, KRIVAJA METALI, 27939.60 BAM"
budget 3
let a = spawn ask("second")
print calls_left()
print await a
print t.amount
```
Receipt — the point of the language:

```gama
let total = 117.00
prove invoice = { invoice: "MOCK-2026-001", count: 1, total: total }
print invoice
verify invoice
```
Tools and the agent loop (`agent` type-checks; a live run needs an endpoint and the gate):

```gama
tool lookup_price(sku: Text) -> Decimal { return 199.00 }
grant model
grant tool.lookup_price
print tools()
print capabilities()
print agent("What does sku A cost?", 3)
revoke tool.lookup_price
```

## 3. Commands

- `gama-l check FILE --json-errors` → `{"ok": true, "file": ...}` or
  `{"ok": false, "errors": [{code, kind, message, line, col}]}`.
- `gama-l schema [FILE]` → keywords, builtins + effects, types, and the file's
  `records`/`enums`/`functions`.
- `gama-l new --schema spec.json [--out app.gm] [--name X]` → `record` + `infer Record "TODO"`.
- `gama-l run FILE [--json-errors]` → executes; rc 1 if a `verify` returned `ok: false`.
- `gama-l replay FILE` → two runs in temp ledgers, compares receipts/output/trace.
- `gama-l receipt verify LEDGER [--json]` → `ok: N receipts, chain intact, 0 bad`.

Codes: `E_SYNTAX` = parse **and** `GamaEffectError` (undeclared effect); `E_TYPE` = `GamaTypeError`;
`E_RUNTIME` = `GamaRuntimeError`/`ReturnSignal`; `line`/`col` can be `0`/`null`; checkout: `python3 gamal2.py`.

## 4. Rules that prevent the common failures

- **Declare the effect**: a `fn` calling `sql`/`ask`/`mail`/`sql_write` without it is `E_SYNTAX` /
  `GamaEffectError: function f uses undeclared effects: sql.read`.
- **`prove` names are identifiers**, dotted allowed; a quoted name is `expected IDENT`.
- **One key, one value**: same key + same value reuses the receipt; a different value raises
  `E_RUNTIME: prove: duplicate key 'x' with different value`.
- **`sql` is read-only**: `sql()` rejects anything but `SELECT`/`WITH`, even with
  `GAMA_L_ALLOW_WRITE=1`; writes use `sql_write(...)` + `GAMA_L_ALLOW_WRITE=1` + `GAMA_L_DB`.
- **`ask_json`/`infer`/`agent` need `GAMA_L_ASK_URL`** (`no endpoint: set GAMA_L_ASK_URL`); a
  plain `ask` without it returns `Unavailable`.
- **The agent tool gate needs `gama-decision`**: missing gate = hard error, never a bypass.
- **`match` bodies use braces**, not `=>` (`expected {, got 'print'`); `infer X` for an undeclared
  `X` is `E_TYPE: infer: unknown record X`.

## 5. Worked example (10 lines, checked, run, replayed)

```gama
# invoice.gm: SQL -> pipe -> PDV 17% -> one receipt
let rows = sql("select konto, naziv, mjesto, neto from customers")
let sarajevo = rows | filter mjesto == "Sarajevo"
let neto = sarajevo | sum neto
let pdv = round(neto * 0.17, 2)
let ukupno = neto + pdv
record Posting { neto: Decimal, pdv: Decimal, ukupno: Decimal }
prove invoice.posted = Posting { neto: neto, pdv: pdv, ukupno: ukupno }
print ukupno
verify invoice.posted
```
Observed: `check` → `{"ok": true}`; `run` → `292.50` then `{"ok": true, "errors": []}`; `replay`
→ `same_receipts: true`. ERP variant: `examples/erp/invoice_erp.gm` (`kupdob`, 17% PDV, `32689.33`).

**Do not:** invent `=>` arms, `prove "name"`, effect-free wrappers around `sql`, a second `prove`
with a changed amount, `sql()` for INSERT/UPDATE/DELETE, or treat `infer` as truth. Never edit a
ledger to fix a chain — `receipt verify` prints `hash_mismatch` and exits 1.

## Contracts and the lean forms

```
fn withdraw(balance: Decimal, amount: Decimal) -> Decimal
  requires amount > 0
  ensures result >= 0
{
  return balance - amount
}
```

`check` rejects a malformed clause with `E_CONTRACT` (not boolean, unknown name, or `result` inside
`requires`). `requires` runs before the body, `ensures` after, with `result` bound. Both are runtime checks:
a violation stops the call (`withdraw: requires clause failed`), and the checker does not prove
them — say "runtime contract" when you describe them.

Shorter forms that parse identically:

```
x = 1                               # declares when x is not bound yet
x: Int = 1                          # instead of: let x: Int = 1
fn double(n: Int) -> Int = n * 2    # instead of a block with return
```

`gama-l new --schema spec.json --full` writes a whole program (record, `infer`, `prove`,
`verify`) instead of only the record.
