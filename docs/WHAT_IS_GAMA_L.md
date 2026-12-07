# What GAMA-L is

A small typed language whose output is not a log but a **receipt**: a program declares the effects it
will have, an agent (or a person) writes it as one `.gm` file, and every `prove` it makes lands in a
hash chain that a different process checks offline. When a run touches a model, the run can be
packed into an **audit bundle** whose model calls are hashed, attestation is labelled (never
inflated) and which can be **re-run from the recorded answers** with no model and no network.

It is an interpreter over CPython (3.10+, Apache-2.0), not a compiler. About 7,000 lines of
interpreter, 3,700 tests, no runtime dependencies.

## The language

- typed (`Int`, `Decimal`, `Text`, `Bool`, `List`, `Table`, `Json`, records, enums, generics),
  pipe-oriented (`rows | filter konto == "211008" | sum neto`), with `match` and `Result`.
- **effects are declared and checked**: `effects { sql.read }`, and the builtins that read SQL, call a
  model, send mail, touch the filesystem or the network each carry their effect name.
- **contracts at the call boundary**: `requires` / `ensures` are evaluated on entry and exit; `check`
  rejects a malformed clause with `E_CONTRACT` (a well-formedness check, not a proof).
- `prove name = value` writes a chained receipt; `verify name` recomputes it.
- token-lean forms for code an agent writes: `x = 1`, `fn f(n: Int) -> Int = n * 2`.

## The four ideas that make it different

1. **The record is the product.** `gama-l receipt verify` recomputes every hash, follows `prev`, and
   exits 1 on one changed byte. A receipt can be countersigned by a witness (Ed25519, optionally
   ML-DSA-65) and the verifier is pure Python, so nothing of ours has to run.
2. **Replay is a claim with a check.** `gama-l replay` runs a file twice and compares receipts and
   trace; events are ordered by the program, not by completion, so parallel runs compare equal.
3. **An audit bundle binds the program, the calls and the receipts.** `bundle build` hashes the
   source, records each model call's prompt and response hash plus the response, and seals the whole
   thing with a manifest; `bundle verify` checks it offline; `bundle verify --rerun` serves the
   recorded answers and demands identical stdout, receipts and trace. `bundle seal` signs the
   manifest with Ed25519; `verify --pubkey` pins the signer; `bundle diff` names the first divergence.
4. **Provenance is graded, never assumed.** Each model call is `provider-signed`, `replayed-from-weights`
   or `unattested`, and the bundle reports what it has. `--require-signed --provider-key` refuses
   anything that is not signed by the key you pinned.

## The agent layer (2.1+)

- `infer Ticket "..."` — the record declaration is the JSON schema; the answer comes back typed, or
  the call fails naming the field.
- `spawn` / `await` under one shared `budget`; `calls_left()`.
- `tool name(args) -> T { ... }` with a machine-readable `tools()` schema and `grant` / `revoke`
  capability tokens.
- `agent("task", steps)` — the model picks a declared tool or answers, in strict JSON; each turn
  spends budget; every tool call passes a decision gate before it runs.
- **Proof of refusal**: a denied call leaves a chained receipt (`refused_<tool>_<args sha>`) with the
  decision, the tier and the reason, so an audit shows what ran *and* what was stopped.

## The tooling

`gama-l play` (60-second demo) · `repl` · `debug --break` (s, c, p, l, b, q) · `fmt` · `lsp` ·
`test FILE` with `assert`/`expect_eq` · `check --json-errors --all-errors` (stable codes,
positions) · `schema` (surface as JSON) · `new --schema --full` (a program from a JSON schema) ·
`pkg resolve|fetch` (semver `^ ~ ranges *`, hosted registry, sha256 verified) · `serve` (HTTP
`/check`, `/run`, `/schema` and a playground page) · `guide` (the authoring docs ship inside the
wheel) · `gama_mcp.py` (`gama_check`, `gama_schema`, `gama_run`, `gama_version`).

## What it is not

- not a compiler, no wasm/native target;
- receipts are a SHA-256 chain; with a key they are Ed25519-signed by default (`receipt keygen`), and
  a witness countersignature or a sealed bundle adds a second party. The model still does not sign
  its own answer — that is the provider's job, and the attestation level says whether it happened;
- the decision gate is a deterministic rule engine, not a proof of intent; its decisions can now be
  signed and replayed (`gama_policy`), and a refusal leaves a signed receipt;
- contracts are runtime checks, not SMT proofs;
- a receipt proves the bytes were not altered after writing; it does **not** prove the arithmetic,
  the rate or the rounding were right — `gama_money` makes the rule part of the record so a reviewer
  can disagree with a stated rule instead of guessing one;
- nested record schemas are validated shallowly;
- no hosted playground (the playground is local), no Marketplace extension (the `.vsix` is built but
  unpublished), no production registry server (the client is done);
- no external users yet.

## Reproduce

```bash
pip install gama-l
gama-l play                 # a proof, written and verified in a second process (~1 s)
bash docs/demo.sh           # the whole product offline: test, debug, receipt, tamper, bundle
bash docs/demo-agent.sh     # the agent half, against a real model
```
