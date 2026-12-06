# Review in five minutes

Eight commands, run on 2026-12-06 from a clean `python3 -m venv` on Ubuntu 24.04, Python 3.12.
Outputs below are pasted, not summarised. Nothing here needs a database, a network, an API key or
our servers.

```bash
python3 -m venv v && . v/bin/activate
pip install gama-l==2.0.23
```

### 1. It is installed and reports its own version

```console
$ gama-l --version
gama-l 2.0.23
```

### 2. The health check is real (8/8, including the parts that usually lie)

```console
$ gama-l doctor
[ok] lsp - main, completion, hover, definition, references, document_symbols, semantic_tokens, code_actions, formatting, rename
[ok] sql - denied without flag, insert with GAMA_L_ALLOW_WRITE=1, row verified
[ok] package - path dependency installed, import/run -> 42
doctor: OK (8/8)
```

### 3. One command runs a proof and verifies it in a **different process**

```console
$ gama-l play
1. run    /tmp/gama-l-play-o6n_ohtn/proof.gm
     {"ok": true, "expected": "da92e4825c8ad7f96e56f90fe29ea5ffeec6393ff6797d6d23d580749e602dbc", "errors": []}
2. verify proofs.jsonl  (different process, offline)
     {"ok": true, "records": 1, "bad": [], "warnings": []}

play: ok — a receipt was written and a second process verified it.
```

### 4. The same file run twice gives the same receipt, or the command says it does not

```console
$ gama-l replay invoice_erp.gm
{"ok": true, "runs": 2, "receipts": 1, "same_receipts": true, "same_output": true,
 "first_receipt": "f6a26fe1cf944367d5e50bb3887cb48bcf781ec4d59531e509863da8014a759e"}
```

### 5. The vertical: 17% PDV on the `kupdob` fixture, one posting

```console
$ GAMA_L_DB=./kupdob_demo.sqlite GAMA_L_PROOF_LEDGER=./p.jsonl gama-l run invoice_erp.gm
[{"naziv": "KRIVAJA METALI d.o.o."}]
27939.6
4749.73
32689.33
{"ok": true, "expected": "f6a26fe1cf944367d5e50bb3887cb48bcf781ec4d59531e509863da8014a759e", "errors": []}
```

### 6. An auditor's command: recompute every hash, follow the chain

```console
$ gama-l receipt verify p.jsonl
ok: 1 receipts, chain intact, 0 bad
```

### 7. Change one number and it fails, with a non-zero exit

```console
$ sed -i 's/32689.33/32689.34/' p.jsonl && gama-l receipt verify p.jsonl
bad #1 invoice.posted: hash_mismatch, id_mismatch
rc=1
```

### 8. The suite, from the wheel (the full 3,494-test suite ships with the source checkout)

```console
$ gama-l test
the full test suite ships with the source checkout (python -m unittest discover -s tests).
running the shipped examples instead:

  ok   proof.gm
  …
11/11 examples ran
```

---

## What this does not claim

- **Not a compiler.** It is a tree-walking interpreter over a Python host. The bytecode IR exists
  but is opt-in and slower on some shapes (`records` 0.41× in `scripts/bench.py`).
- **Receipts are not public-key signatures by default.** They are a SHA-256 hash chain with an
  optional HMAC; HMAC proves origin only among key holders. A witness countersignature (Ed25519,
  optional ML-DSA-65) can be attached and is verified by `gama-l receipt verify`.
- **Not a proof of correctness.** A receipt says "this value was recorded and the chain is intact".
  It does not say the value is right, or that the code that produced it was honest. The
  observer problem is unsolved and stated as such.
- **Not an operating system.** `gama-os/` is a 93-line provisioner for an already-installed Linux;
  the repository says "experiment" in its README and the roadmap says "not a bootable image".
- **Not production ERP.** It reads SQL (SELECT/WITH only unless `GAMA_L_ALLOW_WRITE=1`), references
  the ERP, and does not replace it. The example is a fixture, not a live connection.
- **No external users yet.** Zero issues, zero pull requests, zero stars at the time of writing.
  The download counts are not evidence of adoption.
