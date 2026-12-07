# CLAUDE.md

This repository is written to be edited by a coding agent. The authoritative authoring guide is
[`AGENTS.md`](AGENTS.md); this file is the short version for Claude-based clients.

## The loop

```
gama-l schema                 # the surface as JSON: keywords, builtins, effects, agent forms
gama-l new --schema spec.json --full --out app.gm    # record + infer + prove + verify
gama-l check app.gm --json-errors                   # one JSON object, stable codes
gama-l run app.gm
gama-l receipt verify ledger.jsonl
```

## Rules that prevent most failures

- Declare effects: a function that reads SQL or calls a model must say `effects { sql.read, ask }`.
- `requires` / `ensures` are checked at call time; `check` only rejects a malformed clause
  (`E_CONTRACT`).
- `x = 1` declares when `x` is not bound; on a bound name it is an assignment.
- `prove name = value` writes a receipt; the same name with a different value is refused.
- `sql` is read-only unless `GAMA_L_ALLOW_WRITE=1`; `ask`/`infer` need `GAMA_L_ASK_URL`; the agent
  loop's tool calls pass a decision gate (`gama-decision`) and refuse when it is absent.

## Where the truth lives

`SPEC_AGENT.md` for the agent layer, `CONFORMANCE.md` for what is missing, `REVIEW.md` for the eight
commands a reviewer runs. When this file and those disagree, they win.
