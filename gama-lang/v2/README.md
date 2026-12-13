# GAMA-L

Author ORCID: [0009-0007-2572-9841](https://orcid.org/0009-0007-2572-9841)

A small typed language for auditable business actions: one `.gm` file reads SQL, asks for a human
decision, executes once, and emits a receipt that anyone can check offline.

- an interpreter, not a compiler: Python 3.10+, Apache-2.0, no third-party dependencies
- `sql`, `ask`, `prove`/`verify`, `match`, declared effects, a formatter, an LSP, a REPL
- money with the rule said out loud: `money(x, "BAM")`, `vat(net, 0.17)`, `vat_lines([...], 0.17)`,
  `parse_money("1.234,56")`, `fmt_money(x, "BAM")` — ISO 4217 minor units and `half_even` /
  `half_up` as an argument, so a posted cent is a decision and not an accident
- stdlib for small programs: `read_file` / `write_file` (confined to `GAMA_L_FS_ROOT`), `date_add`,
  `parse_currency` ("1.234,56" and "1,234.56"), `json_parse`, `http_json` (https only, no
  redirects, optional headers); fs and network are capability-gated and each read/write/fetch is a
  trace event
- a **core subset** of `SPEC_2.0.md`; what is missing is listed in `CONFORMANCE.md`
- receipts are a hash chain, optionally HMAC-signed or Ed25519-signed. They prove the bytes were not
  altered after writing; they do **not** prove the arithmetic or the decision were right
- **public-key receipts**: with a key present (`gama-l receipt keygen .gama/receipt.key`) every
  `prove` is signed with Ed25519 over the same bytes the hash covers; `receipt verify` checks it and
  `GAMA_L_PROOF_PUBKEY` pins the signer. Without a key the ledger stays HMAC or unsigned, exactly as
  before
- **Streebog and GOST signatures** (`gama_gost`): the GOST R 34.11-2012 256-bit digest and
  GOST R 34.10-2012 verification, tables and parameters transcribed from RFC 6986 and RFC 7091, tested
  against both RFCs' own vectors (the generator, `d*P`, `v`, `z1`, `z2` and the accepted signature).
  `receipt sigalg verify --alg gost-2012-256` uses it; the RFC test-parameter curve is what is
  implemented, not the `id-tc26` parameter sets
- **a second signature scheme**: `receipt sigalg verify --alg sm2-sm3 --pubkey KEY --sig SIG --msg M`
  verifies SM2 over SM3 (GB/T 32918, GM/T 0003) in plain Python, including the standard user id and
  SPKI/PEM keys — checked against signatures made by OpenSSL, not by us. `receipt sigalg list` names
  the schemes. Verification only: this never signs, and receipts themselves still use Ed25519
- **a ledger you can audit as a book**: `receipt anchor` writes `{head, count, at}`, `receipt audit
  --anchor` reports `head_changed` / `truncated` when a ledger is shortened, `receipt cosign --role
  approver` adds a second signature over the same hash (`verify --require-signers N` demands N
  distinct keys), and `receipt qr` emits a 272-character TLV blob (head, count, key id, signature)
  that a scanner checks offline. Without `--pubkey` the scan checks only the shape and says so
  (`signature_checked: false`); with it, the signature and the signer are checked. `canon` / `doc_digest` give the named canonical form `gama-l.jcs1`
- **two copies, merged only when decidable**: `receipt merge A B --out C --proof P` takes the longer
  copy when the short one is its prefix, writes a signed proof naming both heads and the shared
  prefix, and refuses with `merge_diverged` at the first index where the copies disagree
- **two copies, compared**: `receipt diff A B` reports the shared prefix, the first divergence and
  the records present on only one side — an extended copy shares its whole history, a rewritten one
  parts at the edited record
- **coverage, not just totals**: `receipt close-cover DIR` (or a list of files) sorts a set of closings and
  reports the gaps (`{"after": 1, "before": 3, "missing": 1}`), the overlaps, and a broken
  `prev_close` chain — three tidy months with April missing is a finding, not a detail
- **a month, not an index range**: `receipt close LEDGER --period 2026-12` selects the receipts whose
  timestamp falls in that month (UTC) and refuses if they are not consecutive — a period may not be
  closed around a hole
- **a table for the accountant**: `receipt close-csv LEDGER` prints `account,currency,count,total`
  rows plus a `TOTAL` row when the period holds one currency, and omits the total when it does not —
  adding BAM to EUR is refused here as everywhere else
- **failures that say what to do**: `receipt verify|audit|close-verify|doc-chain|close-pack-verify
  --explain` prints one line per failure — what was being checked, what failed, and the command that
  settles it — instead of a bare code
- **a CI step that leaves a receipt**: `.github/actions/attest-run` runs a command and writes a
  signed record of it (argument digest, exit code, output digest, duration), uploads the ledger as an
  artifact and puts the head in the job summary; the step fails with the command's own exit code
- **a journal, a ledger and a lock** (`gama_journal`): `receipt journal-post J ENTRY.json` appends a
  balanced, numbered, chained entry (debits must equal credits; one side per line);
  `receipt journal-balance J [--period 2026-12]` is the trial balance computed from it;
  `receipt journal-lock J --period 2026-12` closes the month, after which an entry dated inside it is
  refused with `period_locked` and the journal is left byte-for-byte unchanged;
  `receipt journal-gm J` writes the journal as `prove` statements so it also lives in the receipt chain
- **checked in a tab, not on our server**: `docs/verify.html` is one static file — drop a `.gamab` on
  it and it checks the manifest digests, every receipt hash, the chain, `close_id`, the total and the
  Ed25519 signature with WebCrypto, all locally (tested in headless Chromium: 10 checks PASS on a good
  bundle, and on a one-byte change it names `receipts.jsonl` and fails)
- **any command can leave a receipt**: `receipt run-wrap --tool name -- cmd args` gates the call,
  runs it, and writes a signed record with `argv_sha256`, exit code, `stdout_sha256`, duration and the
  decision — the arguments themselves never enter the ledger. The MCP server exposes the same as
  `gama_wrap`, restricted to absolute paths named in `GAMA_MCP_WRAP_ALLOW`
- **an ERP export, with the dialect said out loud**: `receipt import-csv export.csv --map map.json`
  reads `1.234,56` and `1,234.56` as the same number because the map names the delimiter and the
  decimal separator; the same export in two dialects closes to the same hash. An unbalanced period is
  `close_unbalanced`, a bad cell is `close_not_amount` with its line number
- **one file for a reviewer**: `receipt bundle LEDGER --out review.gamab --key K` writes a single
  reproducible zip (closing, the receipts it sums, a README, a manifest); `receipt verify-bundle
  review.gamab --pubkey issuer.pub --require-signature` checks it with no ledger, no directory, and
  no network — a changed byte is reported as `file_changed: receipts.jsonl`, an extra member as
  `unexpected_file`
- **a package a reviewer can carry**: `receipt close-pack LEDGER --out DIR --key K` writes
  `close.json`, the exact `receipts.jsonl` it sums, and a `manifest.json` of their sha256 and sizes;
  `receipt close-pack-verify DIR` recomputes the closing from the receipts alone and names any file
  that changed (`file_changed: receipts.jsonl`) — no access to the original ledger needed
- **a time you do not control**: `receipt timestamp LEDGER --out tsa.json` sends the ledger head to an
  RFC 3161 Time-Stamp Authority and stores its signed reply; `receipt timestamp-verify tsa.json` checks it
  offline. The honest limit is in the code: the reply carries the TSA's certificate, so verifying against
  that chain proves the token is self-consistent — pin the TSA fingerprint (`--tsa-fingerprint`) to prove
  *who* signed the time
- **a time nobody administers**: `receipt ots LEDGER` writes a one-screen head file
  (`gama-l head` / `head …` / `count …`) and submits it to the public OpenTimestamps calendars; the `.ots`
  proof becomes final when a Bitcoin block commits to it. A fresh proof is **pending**, and the CLI says so
  with exit code 3 rather than calling it confirmed; `receipt ots-verify proof.ots` re-checks it later and
  names the block once there is one. Needs the `ots` client (`pip install opentimestamps-client`)
- **a head you can publish somewhere else**: `receipt publish LEDGER --to URL --key K` prints exactly
  what would leave the machine (`head`, `count`, `at`, `key_id`, Ed25519 signature) and sends nothing
  without `--yes`; `receipt witness-check WITNESS --ledger L` then catches a shortened ledger
  (`head_mismatch`, `count_mismatch`) and a forged witness signature (`bad_signature`)
- **a closing that can be recomputed**: `receipt close LEDGER --key issuer.key` recomputes the whole
  chain and emits a signed `gama-l.close/1` record naming the window (`from_index`/`to_index`),
  `head`, `records_digest`, per-account totals, `accounts_digest` and `prev_close`; `receipt
  close-verify CLOSE --ledger L` recomputes every field and reports which one moved. Amounts must be
  decimal strings in a known currency — a float, a missing amount, a third decimal in BAM or two
  currencies in one account is refused (`close_float_amount`, `close_not_amount`, `close_scale`,
  `close_mixed_currency`) rather than summed into a wrong total
- **a document QR**: `receipt doc-qr DOC --key K` puts one invoice's `doc_id`, `pih`, `total` and
  currency into the same TLV a scanner already reads (376 characters), signed over `doc_id|pih`;
  `receipt doc-scan --pubkey` verifies it, and without a key it says `signature_checked: false`
- **a fiscal document chain** (`gama-l.invoice/1`): `receipt doc-chain FILE --seal OUT` assigns each
  document a `pih` (previous id, 64 zeros for the first) and a `doc_id` = digest of the canonical
  document including `pih`; `receipt doc-chain` then reports `doc_id_mismatch`, `broken_chain`,
  `doc_id_reused`, `number_reused`. This is the shape CFDI/NF-e/ZATCA/ETA share, not a claim of
  compliance with any of them
- **both sides of the gate are in the chain**: an allowed tool call writes
  `allowed_<tool>_<args8>` with the gate's decision, tier and `args_sha256`; a refusal writes
  `refused_<tool>_<args8>`. Proceeding under `GAMA_L_ASSUME_APPROVED=1` records
  `approver: "unrecorded"` (or `GAMA_L_APPROVED_BY`), so a bypass cannot look like a human approval
- **authority enforced before the run, not audited after it**: with `GAMA_L_DELEGATION=live.json`
  (or a comma-separated root..leaf chain) the program refuses to start under an unsigned, expired or
  revoked delegation — `delegation_invalid` / `delegation_expired` / `delegation_revoked` — and no
  receipt is written; `receipt revoke --delegation D --key K` signs the withdrawal, which is a
  separate object so the delegation itself stays immutable
- **signed authority with a scope**: `receipt delegate --max-amount 500 --tools pay --expires
  2027-01-31` signs a delegation; `receipt check-delegation --parent` refuses a child that widens
  the amount, adds a tool, or extends the expiry (`amount_widened`, `tools_widened`, `expiry_extended`),
  and `--chain root,middle` verifies every hop so a widening cannot hide above the leaf
- **contracts can be decided statically, sometimes**: `gama-l check FILE --contracts --assume
  n=1..10` proves a clause (`n >= 0` under `n in [1,10]`), refutes one no input can satisfy
  (`requires 2 > 3`), and otherwise says `unknown` — the three answers are printed, and `unknown` is
  never counted as success
- **contracts on functions**: `requires` and `ensures` clauses are checked at call time; a violated
  clause stops the call with the function's name. `check` also rejects a malformed clause
  (`E_CONTRACT`: not boolean, or `result` used in `requires`). They are runtime contracts, not proofs
- **token-lean forms**: `x = 1` or `x: Int = 1` (no `let`) and `fn double(n: Int) -> Int = n * 2`
  (no braces, no `return`); on a three-line program that is 13 tokens instead of 19
- **`gama-l serve`** starts a local HTTP service and a playground page (`/`), so an agent that is
  not Python can `POST /check`, `POST /run`, `POST /close`, `POST /audit`, `POST /pack`, `POST /merge` and `GET /schema`; `/run`
  returns the receipts and the verifier's verdict, `/close` returns the closing body (unwrapped from
  `{"ok", "close"}` so its `close_id` stays verifiable), and no endpoint will sign — the key stays
  where the CLI is
- **agents are the first author.** An agent gets `gama-l schema` (the surface
  as JSON), `gama-l new --schema spec.json` (a typed skeleton from a JSON schema) and
  `gama-l check FILE --json-errors` (one JSON object with stable codes `E_SYNTAX` / `E_TYPE` /
  `E_RUNTIME` / `E_CONTRACT`, line and column), with `--all-errors` reporting one failure per
  top-level statement instead of stopping at the first. `AGENTS.md` is the authoring guide; `skills/gama-l/SKILL.md` is the
  same for a skill-aware client
- an optional agent layer (2.1): `ask_json` / `infer` with declared shapes, `spawn` / `await` under a
  shared `budget`, `grant` / `revoke` capability tokens, `tool` declarations, and an `agent` loop
  whose tool calls pass a decision gate before they run. The gate needs `gama-decision`; without it
  the loop refuses rather than bypasses. Nothing here adds a required dependency

The whole product in about a minute, with no model and no network: `bash docs/demo.sh`
(transcript: `docs/demo-all.png`). With a model: `bash docs/demo-agent.sh`. The one-page
explanation is `docs/WHAT_IS_GAMA_L.md`.

```bash
python3 -m venv .venv && . .venv/bin/activate    # Ubuntu/Debian refuse a system-wide pip
pip install gama-l
gama-l play                # a proof, run and verified in a second process (~1 s)
gama-l repl                # interactive; state persists across lines, :help for commands
gama-l doctor              # 8 checks: parser, checker, examples, ledger, sql, package, lsp, format
```



## Releasing

`docs/RELEASE.md`: publish through the tag, never with `twine` — a token upload has no PEP 740 provenance
and the file is immutable, so the gap cannot be fixed later (3.33.1–3.34.1 are in that state).

## Data and trust, per control

`docs/data-and-trust.md` lists every control with the file that performs it and the test that holds it —
and a test (`tests/test_data_and_trust.py`) fails if a file or test named there disappears, so the page
cannot describe a control that no longer exists. The shape is borrowed from We Lock AI's Lumos, whose
inventory we thought was the right idea; the anti-rot check is ours.

## Independently listed

Third parties have indexed this work without being asked: NodeKya grades `gama-decision-os` **A**
(100/100 capability scan), Glama lists `gama-fastpath` as an MCP server, and
`opensiro/vsm-harness-index` records `gamai-trust-layer-rush` as included. None of them runs the code;
they read metadata, which is why the version on those pages can lag. The strongest signal we have is not a
listing: another project (`herman-prod/aarm#22`) runs our `gamai.receipt/1` shape and asks for offline
verification.

## Prior art, cited

The thesis "an agent's action should carry a proof" is not ours alone. Kadyrbek and Mansurova published
*Proof carrying agent actions enable verifiable licensing of language model tool use* (Scientific Reports,
2026, doi:10.1038/s41598-026-74900-x) before our first DOI; it describes a licensing scheme over tool use.
GAMA-L differs in what it is: a language whose own execution emits the receipt, with the closing, journal
and period lock as first-class operations, rather than a licensing layer applied to someone else's calls.
We cite it because a reader will find it first, and because "we did not know" is not a defensible claim.

Two more precede us and deserve naming: Zexun Wang, *Proof-Carrying Agent Actions: Model-Agnostic
Runtime Governance for Heterogeneous Agent Systems* (arXiv:2606.04104, 2026 — 20 citations as of
2026-12-12) and Rogério Figurelli, *Governed Agentic AI: Proof-Carrying Actions, Scoped Authority, and
Revocation* (Zenodo, 2025, doi:10.5281/zenodo.18012317). GAMA-L's difference stays the same and is
narrow: the receipt is produced by the language's own execution, with closing, journal and period lock
as operations, rather than by a governance layer wrapped around somebody else's calls.

## Run

```bash
pip install gama-l

printf 'print "Zdravo iz GAMA-L 2"\n' > hello.gm
gama-l run hello.gm            # Zdravo iz GAMA-L 2
gama-l check hello.gm          # OK
```

### Quickstart (60 seconds): a provable computation

`prove` records a value in a hash-chained ledger; `verify` recomputes it. No
network, no database — the receipt is the point.

```bash
cat > proof.gm <<'EOF'
let total = 117.00
prove invoice = { invoice: "MOCK-2026-001", count: 1, total: total }
print invoice
verify invoice
EOF

gama-l run proof.gm
```

```
{"name": "invoice", "value": {...}, "sha256": "c6b3c72a...", "prev": "GENESIS", "id": "c6b3c72a0722537d", ...}
{"ok": true, "expected": "c6b3c72a...", "errors": []}
```

Change `total` and the `sha256` changes — that is what makes the proof usable in
an audit trail.

Other entry points:

```bash
gama-l test                    # conformance suite
gama-l doctor                  # environment check
gama-l fmt --check hello.gm    # exit 1 if the file is not formatted
```

## Package manager (local + git)

```bash
python3 gamal2.py pkg init .
python3 gamal2.py pkg install .
python3 gamal2.py pkg update .
python3 gamal2.py pkg list .
python3 gamal2.py pkg search registry.json
python3 gamal2.py pkg add registry.json math 0.1.0
```

```toml
[dependencies]
math = { path = "math" }
lib = { git = "https://github.com/your-org/your-lib.git", rev = "v1.2.0" }
```

Path dependencies must stay inside the project root; symlinks are rejected.
Git dependencies clone into `.gamal/cache/<name>` and are pinned in
`.gamal/lock.json`; reinstall fails on a lock mismatch until `pkg update`.
Modules resolve from `.gamal/modules/<name>` via `import "name/file.gm"`.
A local/static registry is a JSON file (path, `file://`, or `http(s)://`)
consumed by `pkg search|resolve|add`. For a loopback/private HTTP registry set
`GAMA_L_REGISTRY_ALLOW_PRIVATE=1` (the client blocks private hosts by default).
Serve one with:

```bash
python3 gama_registry_server.py --registry registry.json --port 8089
```

Any git URL (including private remotes) works with the host's git credentials.

## Editor support (LSP, stdio)

```bash
python3 gamal2.py lsp
```

JSON-RPC language server: `initialize`, `didOpen/didChange/didSave`
diagnostics, completion, hover, signature help, definition, references,
document symbols, semantic tokens, code actions, rename, document formatting,
`shutdown`, `exit`. Malformed frames return a JSON-RPC error and no longer
kill the server; multiline strings keep correct line/column positions.
Positions are converted between LSP UTF-16 and Python indexes.

Completion covers the current keywords, types (`Function`, `Result`, `Table`,
`Json`, `Null`, …), all builtins with signature details, document `let`/`fn`
names, and import aliases. For `import "lib.gm" as <cursor>` the only
inferable alias is a sanitized module filename stem; it is omitted when it
collides with a top-level name or an existing alias. After `alias.`, completion
and hover read the imported file's direct top-level `fn` declarations
(namespaced completion does not list module `let` constants yet).
Signature help works for known builtins, user `fn`/lambda-typed `let` values,
and namespaced module functions.

Generic named functions are reflected in hover and signature help with their
declared type parameters (`fn id<T>(x: T) -> T`, `fn pair<A, B>(...)`) and a
`Type parameters: ... (position N)` summary; parameters that use a type
parameter carry a matching `type parameter` note. Completion after `id<`
offers type parameters that are in scope from an enclosing generic function,
then the callee's declared type parameters for context, then the built-in type
names; `fn id<` offers the built-in type names only (type-parameter names are
chosen by the author and cannot be inferred). The core parser supports
`id<Int>(1)` for locally declared generic functions (count/name checks,
formatter round-trip); imported/namespaced generic calls and nested type
arguments are not recognized. LSP signature help also recovers explicit
arguments when the base name resolves to a generic `fn` declaration, and
semantic tokens mark declared type-parameter names as types.

Match-arm patterns get best-effort LSP support even when the core parser
rejects the pattern: arm-head completion offers records, enums and variants,
`Point { ... }` offers the record's fields (inherited ones included), hover on
a pattern record name shows its fields/arity, and hover on a bound variable
infers the field type (record patterns) or the `List<T>` element type. These
record-struct, record-constructor, list and `if`-guard forms are LSP-only and
remain parse errors in the core; a guard after `if` falls back to normal
expression completion, and malformed or unclosed matches stay quiet instead
of crashing.

The core exposes a module's top-level `let` constants as `alias.name`, typed
and evaluated at import time, and module functions see the same renamed
binding. Any other non-declaration top-level statement under an alias
(`print`, `prove`, `verify`, loops, assignments, expression statements) is
rejected (`use` is allowed as a no-op).
Builtin parameter names are LSP-only labels, since the core has no
builtin parameter names. Diagnostics still use the in-memory `check(text)`
path, so a document with an `import` reports the core's "import requires
check_file/run_file" message even though the file would check/run fine on
disk.

A syntax-only VS Code package is in `vscode/` (TextMate grammar + snippets +
a dependency-free LSP client). It highlights `import ... as` namespaces,
`Function`, namespaced calls, lambdas, record `with { ... }` updates,
payload/multi-payload enums, aliased variants (`geo.Color.Red`), `export
fn/let/record/enum`, selective `export { ... }` lists (including `as`
renames), and the postfix `?` operator. Snippets cover those features
(`recordwith`, `payloadenum`, `multipayloadenum`, `payload`, `pair`,
`aliasvariant`, `matchpayload`, `exportfn`, `exportlet`, `exportrecord`,
`tryexpr`) plus `impas`, `callns`, `iife`, and `fnlettype`. Grammar limits:
record-update scopes end at the first `}`, only three-part alias chains are
scoped, and the `as Name` clause of renamed exports is not given a dedicated
scope yet. The extension requires a trusted workspace
before spawning Python, supports `gama-lsp` from PATH or a configured script,
and restarts with bounded backoff.

## Distribution

`pyproject.toml` defines the `gama-l` package and console scripts `gama-l`,
`gama-lsp`, `gama-doctor`, `gama-registry`, `gama-release`; modules are
`gamal2`, `gama_lsp`, `gama_cli`, `gama_fmt`, `gama_doctor`, `gama_mail`,
`gama_registry`, `gama_registry_server`, `gama_ai`, `release`.
The CLI wrapper is `gama_cli.py`. `release.py build` writes deterministic
wheel/tar, `SHA256SUMS`, and `RELEASE.json`; `release.py verify` checks them.

### PyPI publishing

`scripts/publish_pypi.sh` builds a **PyPI-compatible** wheel and sdist with
`python -m build`, runs `twine check`, and uploads only after confirmation
(`--yes` skips the prompt, `--check` builds without uploading). It requires
`PYPI_TOKEN` (username `__token__`). The deterministic `release.py` sdist is for
reproducible artifacts; the standard `build` sdist is the one PyPI accepts.

## Reproducible release verification

`scripts/verify_release.sh` runs the whole release smoke test from a clean
temporary directory (no artifacts are written into the repo):

1. `release.py build` twice and compares the SHA256 of the wheel and sdist to
   prove the build is byte-reproducible;
2. `release.py verify` plus `sha256sum -c SHA256SUMS`, and checks the
   `RELEASE.json` manifest;
3. installs the wheel into a fresh virtualenv and runs `gama-l --help`,
   `gama-l run examples/hello.gm`, and `gama-l doctor --json` (8/8);
4. validates `vscode/package.json` and every referenced extension asset, and
   packages the extension when `vsce` is available offline (otherwise it
   reports the missing tool and never publishes).

```bash
bash scripts/verify_release.sh
```

The wheel ships code only; `gama-l doctor` needs a tree with `examples/`, so
run it from the source checkout or pass `--root` to a directory that exposes
`examples/`.

### Release dry run (recommended gate)

`scripts/release_dry_run.sh` is the single "everything except publish" gate. It
builds twice, verifies hashes, installs the wheel into a fresh virtualenv, runs
the shipped CLI and doctor, checks the wheel with `twine` when available,
packages the VSIX when `vsce` is available, and prints a manifest with versions,
sizes, hashes, and tool availability. All work happens in a temporary directory.

```bash
cd gama-lang/v2
bash scripts/release_dry_run.sh

# Optional: keep the verified artifacts + manifest (outside the repo, e.g. CI)
KEEP_DIST=/tmp/gama-l-dist bash scripts/release_dry_run.sh
```

Exact checks:

1. `release.py build --out dist-a` and `release.py build --out dist-b`; the
   wheel and sdist SHA-256 must match across both builds.
2. `release.py verify --out dist-a` and `sha256sum -c SHA256SUMS`.
3. `python3 -m venv`, install the wheel with `--no-index --no-deps`, then
   `gama-l --help`, `gama-l run examples/hello.gm`, and
   `gama-l doctor --json --root <temp-root>` (8/8).
4. `twine check` on the wheel when twine is installed.
5. `vsce package` (or cached `npx --no-install @vscode/vsce`) when available.
6. A manifest containing the core version, extension version, artifact sizes
   and hashes, doctor result, and tool matrix.

Limitations:

- `release.py` writes a deterministic *source* archive, not a PEP 517 sdist (it
  has no `PKG-INFO`). `twine check` therefore validates the wheel only; the
  sdist is covered by `release.py verify` and `sha256sum`. The sdist is not
  directly PyPI-uploadable.
- `twine` and `vsce` are optional. Missing tools are reported and skipped; real
  build/checksum/install/CLI/doctor failures exit non-zero.
- Byte-reproducibility is checked within a single run on the same
  Python/toolchain (two builds); builds on different Python versions are not
  compared.
- Artifacts are never written into the repository (the `dist/` directories are
  git-ignored) and nothing is published. `KEEP_DIST` is only for CI/scratch
  space, not for committing.
- `gama-l doctor` runs against the installed wheel by pointing `--root` at a
  temporary directory that symlinks the source `examples/`.

### Release workflow (tag → artifacts; publish is opt-in)

`.github/workflows/release.yml` runs on `v*` tag pushes and on manual dispatch.
It runs the full test suite (Python 3.10 and 3.12), then the release job runs
`scripts/release_dry_run.sh` with `KEEP_DIST` set, validates the workflow YAML,
and uploads `dist` (wheel, sdist, `SHA256SUMS`, `RELEASE.json`, manifest, and
VSIX when packaged) as the `gama-l-release` artifact.

- Concurrency: `release-${{ github.ref }}` with `cancel-in-progress: false`.
- Timeouts: 20 minutes for tests, 30 minutes for release.
- A tag push **never publishes**: it builds and uploads artifacts only.
- Publishing is opt-in via manual dispatch with `publish: true` **and**
  repository secrets. The PyPI step requires `PYPI_API_TOKEN`; the VS Code
  Marketplace step requires `VSCE_PAT`. Without those secrets the publish steps
  are skipped and only artifacts are uploaded.

## Doctor

```bash
python3 gamal2.py doctor
python3 gamal2.py doctor --json
```

Checks Python, module imports, every example parse/run, formatter idempotence,
LSP API (including rename/formatting/code actions), SQL write guard, and a
local package install.

## Formatting

```bash
python3 gamal2.py fmt file.gm          # print
python3 gamal2.py fmt --check file.gm  # rc 1 if unformatted
python3 gamal2.py fmt --write file.gm  # write in place
```

## Opt-in bytecode IR (CLI)

The standalone bytecode IR prototype in `gama_ir.py` is exposed as an **opt-in**
CLI path. The default `run` command keeps using the reference tree-walking
interpreter; nothing about that backend changes.

```bash
python3 gamal2.py ir run FILE.gm        # compile on gama_ir and run on the IR VM
python3 gamal2.py ir compile FILE.gm    # print the instruction listing
python3 gamal2.py ir disasm FILE.gm     # alias for compile
python3 gamal2.py ir compile --json FILE.gm
```

`ir run` parses and type-checks the file with the normal front end, compiles the
checked AST with `gama_ir`, and prints the VM output. `import "lib.gm"`
statements are resolved by the same core loader `run` uses (flattened, with the
project-root bound, cycle detection and depth limit), so imported functions,
constants and records work in the IR backend too. Aliased imports
(`import "lib.gm" as m`) flatten into dotted declarations (`m.fn`, `m.pi`,
`m.Point`, `m.Color`, `m.Option.Some`) and are supported: `m.fn(...)`, `m.pi`,
`m.Color.Red`, payload constructors `m.Option.Some(5)` and positional record
construction `m.Point(1, 2)` (including `let p: m.Point`) resolve against the
same tables as local names. Enum payload declarations, constructors and match
bindings compile the same way locally and through aliases.
`gama_ir.compile_program` on a bare source string has no filesystem context for
imports — use `gama_ir.compile_file` for files. A construct outside the IR
subset exits nonzero with `IRUnsupported: IR does not support ... (line, col)`;
an IR runtime failure reports `IRRuntimeError`; parse/check/file errors keep
their usual message. `compile`/`disasm` print one `index  OPCODE [arg]` line per
instruction (or `{"file": ..., "instructions": [...]}` with `--json`). This is
also reachable as `gama-l ir ...` through the packaged console script.

Exact supported subset:

- Statements: `let`/`:=`, `print`, `if`/`else` (incl. `else if` chains),
  `while`, `for` over list/text, `break`, `continue`, `match` on `Ok`/`Err`
  and enum variants (nullary, one-payload and multi-payload patterns),
  named `fn` definitions, `return` (inside functions), expression statements,
  `prove name = expr` / `verify expr` (hash-chained receipts with optional HMAC or Ed25519
  and the optional persistent JSONL ledger — see below), and `use` as a no-op.
- Expressions: `Int`/`Decimal`/`Text`/`Bool`/`null`, list `[a, b]` and map
  `{k: v}` literals, variables, enum variants and payload constructors
  (`Color.Red`, `Some(5)`, `Option.Some(5)`, `Pair(1, 2)`), `!`/`-`,
  `+ - * / %`, `== != < <= > >=`, short-circuit `&&`/`||`, indexing `base[i]`
  (list/text, reference `int` coercion, negative indices), calls to named
  user-defined functions (recursion and default parameters included), lambda
  expressions `fn(x: Int) -> Int { ... }` compiled to IR function values that
  capture the defining lexical frame, calls through function values (`f(2)`
  for a `Function`-typed binding or parameter), named functions read as values
  (`let g = add`, including namespaced functions), expression callees such as
  IIFEs `(fn ...)(41)` and returned lambdas `makeAdder(5)(37)`, and Result
  propagation
  `expr?` inside a function returning `Result`/`Any` (an `Err` returns from
  that function; `?` elsewhere is `IRUnsupported`), and pipe expressions
  `base | filter <expr> | select a, b | sum a | limit <expr> | count | map a`.
  Pipe stages run left to right on the same value exactly like the reference
  interpreter: `filter`/`limit` sub-expressions are compiled to their own
  code and evaluated with the active row bound (`filter` rows shadow outer
  bindings; `limit` sees the enclosing scope), and `select`/`sum`/`count`/`map`
  use the interpreter's runtime operations, evaluation order and error
  messages. The normal checker rules apply, so column stages (`select`, `sum`,
  `map`, and column-referencing `filter`) need a `Table`/`Any` base; `count`,
  `limit` and constant `filter` work on lists, and the runtime also accepts
  list/text bases from unchecked ASTs. A hand-built AST with an unknown stage
  keyword or missing stage argument is rejected with `IRUnsupported`.
- Builtins: `len`, `text`, `number`, `round`, `Ok`, `Err` only.

Host callables: `run_program(ast, env={...})`, `run_file` and
`compile_file(path, env=...)` accept plain Python callables in the initial
environment. A call evaluates its arguments on the VM, invokes the Python
function with those values and returns the result unchanged as an IR value.
Host callables are ordinary first-class values: they can be aliased, passed as
`Function` arguments, returned from IR functions and called through variables
or expression callees (`(host)(1)`, `makeHost()(2)`). Positional arity is read
from `inspect.signature` when available and checked before arguments run;
signatures that cannot be introspected defer to the call. Host exceptions
become `IRRuntimeError` at the call site's line/col (`host callable NAME raised
TypeError: ...`; an `IRRuntimeError` from the host is re-raised unchanged).
Host calls count against `GAMA_L_MAX_CALL_DEPTH`; Python-side work inside the
callable is not counted by the IR step/expression caps, and no interpreter is
instantiated. Calls are positional only (the language has no keyword
arguments), and host objects are not traversed for methods: bind
`obj.method` itself. Checked sources/files may refer to host names only when
the same `env` is passed to `compile_program`/`compile_file`; those names are
declared as `Function` for checking (runtime precedence still gives a declared
IR function priority over an env binding of the same name).

Not supported (raises `IRUnsupported`; the normal interpreter still supports
them): unresolved `import` nodes (file imports go through
`compile_file`), bare `Attr` expression nodes, record destructuring patterns
(`Point(x, y)` and nested forms are interpreter-only; enum payload variants are
fully supported), list patterns (`[]`, `[a, b]`, `[a, ...rest]`, nested lists),
match guards (`pattern if cond`) and top-level variable patterns (`x if ...`),
and all other builtins (`sql`, `ask`, `split`, `unwrap`,
`wait_user`, mail, remember/recall, ...). First-class calls are checked for
callability and arity before their arguments are evaluated and raise
`IRRuntimeError` with the interpreter's messages. The IR now enforces the same runtime limits as the
interpreter (`GAMA_L_MAX_STEPS`, `GAMA_L_MAX_EXPR_STEPS`, `GAMA_L_LOOP_LIMIT`,
`GAMA_L_MAX_OUTPUT_CHARS`, `GAMA_L_MAX_CALL_DEPTH`) with matching wording and
raises `IRRuntimeError` (a `GamaError`) on exceed. Map
literals are JSON values, so text-keyed maps are not indexable. Successful
programs produce byte-for-byte the same output as the interpreter, and runtime
error messages keep the interpreter's text and line/col.

`prove`/`verify` run on VM proof state, never on a `gamal2.Interpreter`
instance. They reuse the reference module-level canonical-JSON, hash-payload
and ledger-scan helpers, so receipts, `sha256`/`id`/`prev` links, HMAC or Ed25519 `sig`
(`GAMA_L_PROOF_KEY`, `GAMA_L_REQUIRE_SIG`) and intent/lease fields
(`GAMA_L_PROOF_INTENT`/`GAMA_L_PROOF_LEASE`, `GAMA_L_REQUIRE_INTENT_LEASE`)
match the interpreter exactly. `GAMA_L_PROOF_LEDGER=<file>` loads and validates
the JSONL chain at startup, appends under one exclusive POSIX `flock` with a
tail re-read, and refuses to extend a malformed/forked ledger; without `fcntl`
cross-process atomicity is best-effort. Proof statements inherit the IR's
general runtime limits exactly like ordinary statements.

## Implemented

- `import "file.gm"` with cycle detection (relative to the importing file)
- module namespaces: `import "lib.gm" as math`, then `math.add(2,3)` and `math.pi`; plain imports still flatten (including top-level `let`); aliased modules expose top-level `fn` definitions, `let` constants, `record` types and `enum` declarations, evaluated at import time, and reject side-effect top-level statements (`use` is allowed as a harmless no-op). Enums are namespaced (`geo.Color`, `geo.Color.Red`); a module that declares at least one explicit `export` exposes only its exported enums through the alias.
- explicit module exports: `export fn`, `export let`, `export record` and `export enum` mark the alias-visible surface; other top-level declarations stay private but remain callable inside the module. A module with at least one `export` exposes only exported names through `import ... as`; a module with no `export` keeps the legacy behaviour (all top-level `fn`/`let`/`record`/`enum` visible). Plain imports always flatten all declarations under their original names for compatibility. `export` is only allowed at top level; duplicate export names and renamed targets that collide with another top-level name are rejected. Renamed exports use `export <decl> ... as <Ident>`: for `fn` the canonical position is in the header after `effects` (`export fn add(a: Int, b: Int) -> Int as plus { ... }`), while `let`/`record`/`enum` use a trailing clause (`export let pi = 3.14 as PI`, `export record Point { ... } as Pt`, `export enum Color { ... } as Hue`). The alias exposes only the new name (`geo.plus`, `geo.PI`, `geo.Pt`, `geo.Hue`); module code keeps using the original names. Selective re-export lists are also supported: `export { add, pi as PI, Point, Color }` names local top-level `fn`/`let`/`record`/`enum` declarations, optionally renaming each entry on the alias surface (`geo.PI`) while the module and plain imports keep the original name (`pi`). Entries are comma- or newline-separated with an optional trailing comma; `export {}` is rejected. A module with a list (alone or mixed with declaration-level exports) exposes exactly the union of its exported names and hides every unlisted top-level declaration. The list may only name declarations of that same module: imported aliases (`import ... as inner`) and plain-imported names are not re-exportable and produce `GamaError`, as do unknown names, duplicate entries, duplicate alias targets, and alias targets that collide with an existing top-level name.
- `let` with optional type annotation, `:=` assignment
- `fn` and SPEC `make` with typed parameters, defaults, return type, `effects { ... }`
- generic type parameters on named functions with type erasure: `fn id<T>(x: T) -> T { return x }`, `fn pair<A, B>(a: A, b: B) -> Text { ... }`. Type parameters are valid in parameter, return and `let` annotations and are erased to `Any` by the checker/runtime, so a call accepts any argument type. The checker infers a call result from the arguments when the return type is a type parameter (`id(5): Int`, `id("x"): Text`) and otherwise erases to `Any`; non-type-parameter positions keep normal arity/type checks. Duplicate type parameters and duplicate parameter names are rejected. Generic functions remain ordinary first-class named functions (recursion, defaults, higher-order use, and IR compilation with erasure all work). Limits: no higher-kinded bounds; union and intersection (`T: A & B`) bounds and named-function bounds are supported, and generic record/enum bounds are covered by their declarations. Generic lambdas are covered separately. The IR backend supports named-function-as-value for plain and generic functions (type erasure applies to the latter)
- explicit call type arguments on local generic functions: `id<Int>(5)`, `pair<Int, Text>(...)`; the checker validates type-argument count and names, argument compatibility uses the explicit bindings, and the runtime/IR ignore them (erasure). Imported/namespaced generic calls and nested type arguments are not recognized; formatter round-trips explicit arguments.
- union generic bounds: `fn add<T: Int | Decimal>(a: T, b: T) -> T`, `fn show<T: Text | Bool>(x: T) -> Text`; inferred/explicit arguments match any alternative, unknown/duplicate alternatives rejected, formatter round-trips `T: A | B`.
- intersection generic bounds: `fn tag<T: Named & Aged>(x: T) -> Text`; every component must be satisfied (records structurally require all fields of each bound), explicit/inferred args checked, formatter round-trips `T: A & B`, IR erases.
- nested record `with` paths: `o with { inner.x = 9 }` deep-copies only records on the updated path; multiple paths merge, original/aliases unchanged; formatter/IR supported.
- generic record/enum bounds: `record Box<T: Text> { value: T }`, `enum Opt<T: Int> { Some(T), None }`; annotation and constructor inference enforce the nominal bound, aliases rename bound refs, formatter/IR erase.
- return type inference when `->` is omitted: all lexical `return` expressions merge (Int/Decimal -> Decimal; Any absorbs; incompatible -> GamaTypeError; no return -> Any; recursion -> Any); inferred results are visible to callers, methods, lambdas and forward references.
- effect inference when `effects` is omitted: direct and callee effects are computed as a least fixpoint; explicit `effects {}` stays an empty contract and explicit sets still reject uncovered effects; inferred sets stay out-of-band so formatting is unchanged.
- LSP inferred signatures: hover/signature help show `(inferred: T)` and inferred effects when annotations are omitted.
- generic records with type erasure: `record Box<T> { value: T }`, `record Pair<A, B> { first: A, second: B }`, constructors `Box(5)` / `Pair("x", 2)`, annotations `Box<Int>` / `Pair<Text, Int>` (arity checked) and explicit constructor arguments `Box<Int>(5)`. Type parameters are usable in field types and method signatures (`fn get(self: Box<T>) -> T`); they erase to `Any`, while concrete fields keep their type. A `let` annotation binds type parameters for the constructor check (`let b: Box<Int> = Box("x")` is rejected, while erased `Box("x")` is accepted), nested refs (`Box<Box<Int>>`) erase to the nominal base, duplicate type parameters/field names are rejected, namespaced records work (`geo.Box<Int>`, `geo.Box(5)`), and formatter/IR erase explicitly (the IR also compiles method-bearing records). Limits: no bounds, no method-level type parameters (methods use only the record's parameters), and no explicit type arguments on namespaced constructors (`geo.Box<Int>(5)`; annotate the binding instead)
- top-level type aliases: `type UserId = Int`, `type IntBox = Box<Int>`, `type PointList = List<Point>`; aliases are transparent and expanded recursively by the checker in `let` annotations, parameters, returns, record fields, enum payloads and generic arguments. Generic targets are arity-checked (`Box<Int, Text>` and bare `Box` are rejected), duplicate/unknown/cyclic aliases and collisions with builtin types/records/enums are rejected, aliases may be exported and renamed (`export type UserId = Int as Id`), exposed through selective `export { ... }` lists and aliased imports (`geo.Id`), the formatter round-trips them and the IR emits a `NOP` (complete erasure). Union aliases `type Scalar = Int | Decimal` / `type MaybeText = Text | Bool` expand to a union: a value is accepted when it is compatible with at least one branch for `let`, parameters, record fields and enum payloads/patterns; a union return accepts any branch. Union-to-union assignment uses branch inclusion, while narrowing a union value back to a single type is rejected (no flow-sensitive narrowing) except for the existing `Int`/`Decimal` interchangeability. Branches may be base types, records, enums, non-union aliases, or generic record refs (erased to the nominal base); unknown/duplicate branches, nested union aliases and union arity misuse are rejected. Generic aliases `type Boxed<T> = Box<T>` are supported with arity checks and substitution (`Boxed<Int>` -> `Box<Int>`, nested uses included); bounds on alias parameters are not supported
- first-class functions and lambdas: `fn(x: Int) -> Int { ... }`, `let f = ...`, `f(41)`, passing functions as values, named functions as values after definition, IIFE `(fn...)(41)`, and recursive lambdas
- `if` / `else` blocks, `return`
- `for x in list/text`, `while cond`, `break`/`continue`, list/text indexing
- `Ok`/`Err` Result values and `match` arms (`Ok(v)`, `Err(e)`, `_`)
- `expr?` Result propagation: unwraps `Ok`, returns `Err` from the enclosing function; the function must return `Result`
- core builtins: `unwrap`, `unwrap_or`, `is_ok`, `is_err`; `split`, `join`, `contains`, `trim`, `upper`, `lower`, `replace`, `starts_with`, `ends_with`; `keys`, `values`, `has`; numeric `abs`, `min`, `max`, `floor`, `ceil`; text/list `reverse`, `slice`, `index_of`, `sort`; conversion `to_int` (`to_text` is already covered by `text`)
- literals: text, int, decimal, bool, null, list, map
- arithmetic/comparison/boolean operators; a newline immediately after a binary operator continues the expression on the next line (statement boundaries still require the operator to be on the same line)
- pipes: `filter`, `select`, `sum`, `limit`, `count`, `map`
- `ask` (offline mock, or OpenAI-compatible `GAMA_L_ASK_URL`), `sql` (demo table, or read-only SQLite via `GAMA_L_DB`), `remember/recall`
- `wait_user` (non-interactive returns `Denied`; falsy)
- guarded `sql_write` (INSERT/UPDATE/DELETE; needs `GAMA_L_ALLOW_WRITE=1`, rejects DDL/stacked statements)
- guarded SMTP `mail` (needs `GAMA_L_MAIL_ENABLED=1`; config via `GAMA_L_SMTP_*`)
- SPEC syntax aliases: `make`, `ask "..." with context`, `remember a.b = v`, `recall a.b`, `wait user "..."`, `use sql`
- `round(value, digits)`
- stdlib semantics: `abs` preserves Int/Decimal; `min`/`max` take one or more numbers; `floor`/`ceil` return Int; `reverse`/`slice` work on Text and List (`slice(seq, start, end)` is half-open with explicit `0 <= start <= end <= len`, no negative indices); `index_of` returns the first index or `-1`; `sort` returns a new ascending list and requires all numbers or all Text (stable, as Python's sort); `to_int` accepts Int, an integral Decimal, or Text of an optional sign plus digits (surrounding whitespace is trimmed)
- `ask` uses `gama_ai` when `GAMA_L_AI_URL` is set; config via `GAMA_L_AI_KEY`,
  `GAMA_L_AI_MODEL`, `GAMA_L_AI_ALLOW_HTTP=1` for local HTTP; HTTPS by default,
  retries 429/5xx, 1 MiB response cap; redirects are refused
- `prove` (hash-chained receipt, optional HMAC via `GAMA_L_PROOF_KEY`, optional persistent JSONL ledger via `GAMA_L_PROOF_LEDGER`, optional intent/lease binding via `GAMA_L_PROOF_INTENT`/`GAMA_L_PROOF_LEASE`) and `verify` (tamper detection, intent/lease mismatch rejection; `GAMA_L_REQUIRE_INTENT_LEASE=1` requires both env values and a match). Concurrent appends to one ledger are serialized (POSIX `flock`) across tail-read, hash and append, so parallel runs extend a single chain; a forked or malformed ledger is refused by `prove` and reported by `verify`
- runtime limits via `GAMA_L_MAX_CALL_DEPTH` (default 200; the effective cap is additionally clamped to `(sys.getrecursionlimit() - 100) // 4`, so an explicit higher value cannot exhaust the CPython stack — deep recursion raises `GamaError`, never `RecursionError`) and `GAMA_L_MAX_OUTPUT_CHARS` (default 1000000)
- optional global step limit via `GAMA_L_MAX_STEPS` (unset, blank, malformed, or negative = disabled): counts every executed statement dispatch (including nested block and function-body statements) plus one tick per `for`/`while` body iteration; expression evaluation and the function call itself are not counted separately. On exceed raises `GamaRuntimeError` with the count, the limit, and the source line/col. `GAMA_L_LOOP_LIMIT` (default 1000000) still bounds `while` iterations independently; a present but blank or non-integer value raises `GamaRuntimeError` instead of leaking `ValueError`
- optional expression step limit via `GAMA_L_MAX_EXPR_STEPS` (unset, blank, malformed, or negative = disabled): counts every `Interpreter.expr` evaluation; nested calls count individually (e.g. `1 + 2` is three steps: the `Binary` plus both `Literal`s). On exceed raises `GamaRuntimeError` with the count, the limit, and the source line/col. It is independent of `GAMA_L_MAX_STEPS`, call depth, output, and loop limits, and remains counted when the cap is disabled
- the standalone bytecode IR (`gama_ir.py`) enforces all five limits with interpreter parity: `STEP`/`LOOP_TICK`/`EXPR_STEP` VM ops reproduce statement-dispatch, loop-iteration and expression-node counting (including default-argument and pipe-stage evaluation and the extra receiver lookup for dotted method calls), `GAMA_L_LOOP_LIMIT` keeps strict integer parsing, and `GAMA_L_MAX_OUTPUT_CHARS`/`GAMA_L_MAX_CALL_DEPTH` reuse the interpreter's defaults and effective call-depth cap. Exceeding a limit raises `IRRuntimeError` (a `GamaError`) with the interpreter's wording and line/col. `RunResult` exposes `steps`, `expr_steps` and `out_chars` so counts can be compared directly. Scope difference: the IR counts compiled statement/expression nodes (one per emitted node, in evaluation order); constructs outside its subset are rejected at compile time, so they are never counted
- standalone bytecode IR prototype (`gama_ir.py`) for a documented subset: statements/expressions, `if`/`else if`, `while`, `for`, list/map literals and indexing, `break`/`continue`, `fn`, `Ok`/`Err` + `match`, `expr?` Result propagation inside a `Result`/`Any` function, and the core builtins `len`/`text`/`number`/`round`; also records/enums, field access and enum variants; plain and aliased imports resolve through `compile_file` (`m.fn(...)`, `m.pi`, `m.Point(1, 2)`, `let p: m.Point`, `m.Color.Red`, payload constructors `m.Option.Some(5)` and enum matches with payload bindings work); record copy/`with` updates (`p with { x = 3 }`) compile to a new same-type value (shallow, declaration order) and in-place field assignment (`p.x := 3`, nested `l.a.x := 5`, namespaced `geo.origin.x := 7`) mutates the receiver in place with interpreter-matching value evaluation order and runtime errors; generic named functions compile like ordinary functions (type parameters erased); pipe expressions (`filter`/`select`/`sum`/`limit`/`count`/`map`) compile to a single `PIPE` instruction that preserves the interpreter's evaluation order, row scoping and error messages; generic enums compile with type erasure (annotations and payload type arguments are not statically enforced by the IR, but enum identity, variants and payload arity are preserved); record methods compile with a per-nominal method table (receiver bound to `self`, defaults, method-to-method calls, recursion, nested receivers `o.inner.m()` and namespaced `geo.Point` methods) and dispatch only after named functions/enum constructors, matching the interpreter; first-class functions/lambdas, named function values and calls through values compile with closure capture, and host-injected Python callables (`run_program`/`run_file`/`compile_file` `env=...`) dispatch with evaluated args, signature-based arity, wrapped host exceptions and normal call-depth accounting; record inheritance (`Child extends Parent`) flattens fields/methods and dispatches dynamically; runtime limits (`GAMA_L_MAX_STEPS`, `GAMA_L_MAX_EXPR_STEPS`, loop/output/call-depth) match the interpreter; opt-in via `gamal2 ir run|compile` (see above), the interpreter and default `run` backend are unchanged
- enums: nullary `enum Color { Red, Green, Blue }` and payload `enum Option { Some(Int, Text), None }`; values are `Enum.Variant` (nullary) or `Variant(args...)` / `Enum.Variant(args...)` (one or more payloads), annotation `let x: Option = Some(5)`, nominal equality (cross-enum `==` is a type error), and `match` arms `Enum.Variant`, `Variant`, `Variant(x)`, `Enum.Variant(x)`, `_`. Payload printing is deterministic: `Enum.Variant(<field-value>)` where the payload is rendered like a record field value (text JSON-quoted, decimals plain fixed form, `null` for null) and nullary variants print `Enum.Variant`. Wrong payload type/arity, unknown or ambiguous constructors, and nullary/payload pattern mismatches raise `GamaTypeError`. Generic enums (`enum Option<T> { Some(T), None }`) are supported: type parameters and nested type refs are valid payload types and annotations (`Option<Int>`, `Option<Option<Int>>`) with recursive arity checking; type parameters erase to `Any` while concrete payloads keep their checks, and namespaced generic enums (`geo.Option<Int>`, `geo.Option.Some(5)`) work. Limits: a bare constructor must be unique across enums (otherwise qualify `Enum.Variant(...)`); nullary variants cannot be called with `()`; payload variants cannot be used as a bare value; enums remain top-level and distinct from records/functions
- nominal record (struct) types: `record Point { x: Int, y: Int }`, positional construction `Point(1, 2)`, named construction `Point { x: 3, y: 4 }` (local record names only), typed fields, dotted access `p.x` (including nested `l.a.x`), in-place field assignment `p.x := 3` / `l.a.x := 5`, copy/`with` updates `p with { x = 3, y = 4 }`, `let p: Point = ...`, and nominal/value equality. Constructors enforce arity, missing/extra/duplicate fields and field types (`GamaTypeError`); unknown field access is rejected statically when the base type is a record. Assignment resolves the longest dotted variable prefix as the receiver and mutates the record in place (aliases observe the update; namespaced constants such as `geo.origin.x := 7` work). `p with { ... }` type-checks the receiver as a record, rejects unknown/duplicate fields and wrong value types, and returns a new record; the receiver and its aliases are untouched. Unchanged nested record values are shallow-copied (shared), so mutating one through the copy is visible through the receiver, while a replaced field is independent. Wrong field/type, a non-record receiver and an unknown base variable are `GamaTypeError`. Printing is deterministic: declaration-order fields, `Name { x: 1, y: "text" }`, decimals with their plain fixed form, and text JSON-quoted. Record destructuring patterns are supported in `match`: `Point(x, y)` binds the flattened declaration/inheritance field order (inherited fields first), `_` skips a field, and nested patterns such as `Outer(Point(a, b), n)` are allowed when the field type is a record. The checker requires a known record name, exact positional arity, nested pattern/field type agreement and unique binding names, and gives each binding its field type in the arm body. Matching is exact-nominal: a child value does not match a parent pattern (it falls through), and `_` is the usual fallback. The formatter round-trips these patterns; the IR backend rejects them with `IRUnsupported`. Records are exported through aliased imports (`geo.Point`) and their type names are namespaced; positional construction `geo.Point(1, 2)` and `with` updates such as `geo.origin with { x = 1 }` work, while named construction with a dotted name (`geo.Point { ... }`) is not accepted by the parser. Gaps: no overloaded/generic methods; inheritance (`record Child extends Parent`) is supported nominally; static functions are declared as `fn Point.origin(...)`, constructor calls are not first-class values, `record` is contextual (not a reserved word), named construction requires a local declaration, the IR backend now supports records/enums for the documented subset (copy/`with` is supported with the same shallow semantics, and in-place field assignment mutates the receiver with interpreter parity), and LSP has record/enum completion, hover, definition, references and rename
- list patterns and match guards: `match xs { [] => ..., [a] => ..., [a, b] => ..., [a, ...rest] => ..., _ => ... }` and `match n { x if x > 0 => ..., _ => ... }`. A fixed list pattern requires the exact length; `...rest` must be last, requires a binding name (or `_` to skip), matches any longer tail and binds a fresh `List`; nested lists (`[[a], b]`), literal items (`0`, `"x"`, `true`, `false`, `null`), `_` and variable items are supported. The checker requires the subject to be `List`/`Any` for list arms, rejects duplicate binding names across items, nested lists and the rest binding, and types item bindings as `Any` and `rest` as `List` (List has no element type parameter); literal matching is type-aware, so `true` does not match `1`. Guards are parsed after the pattern, evaluated after all bindings are installed (so `if len(rest) > 0` works), must be `Bool`, and a false guard falls through to the next arm; a final guard miss raises the normal `match: no arm matched`. A bare lower-case label is a variable pattern binding the whole subject (needed for scalar guards); qualified and upper-case labels keep their enum/record meaning. Record destructuring patterns are unchanged. The formatter round-trips all forms; the IR backend rejects list patterns, guards and variable patterns with `IRUnsupported` (existing Ok/Err/enum arms are unchanged).
- LSP completion/hover for records/enums (fields, variants, declarations) and VS Code grammar/snippets
- reproducible benchmark suite (`scripts/bench.py`) for interpreter vs IR and core operations
- record methods: `record Point { x: Int; y: Int; fn sum(self: Point) -> Int { return self.x + self.y } }`, call `p.sum()`, `self` bound to the receiver, method-to-method calls, defaults, recursion and receiver mutation; per nominal record; methods may use the record's type parameters but cannot declare their own; no overloading; static functions are declared as `fn Point.origin()`; inheritance is supported nominally; the IR compiles these with interpreter parity (including unchecked unknown-method/arity/non-record errors)
- generic lambdas: `fn<T>(x: T) -> T { ... }`, `fn<A, B>(...)`, erasure, higher-order use; explicit type args supported for `let NAME = fn<...>` only
- generic type bounds on named functions: `fn show<T: Text>(x: T) -> Text`, `fn numeric<T: Int>(...)`; one nominal bound per parameter (base type, record or enum), checked at inferred/explicit calls, erased at runtime
- record static functions: `fn Point.origin() -> Point`, `fn Point.of(x: Int) -> Point`, call `Point.origin()`; no receiver/self, namespaced `geo.Point.of`; value methods unchanged
- record inheritance: `record Dog extends Animal { ... }`; inherited fields come first, positional construction takes parent then child fields, methods are inherited with exact-signature overrides, `Child` is a nominal subtype of `Parent` in let/params/returns/fields, and equality stays nominal. Cycles/unknown parents/duplicate fields are rejected; the IR compiles inheritance with interpreter parity (inherited methods, overrides and dynamic dispatch on the actual value). LSP completion/hover/symbols show inherited members and `extends`.
- structural record compatibility (static checks only): a record value `S` is compatible with a target record `T` when `S` declares every `T` field with a compatible type; extra `S` fields are allowed, missing/wrong-type fields are rejected. It applies where nominal compatibility was already used: `let` annotations, function arguments and returns, record field values (positional and named construction, `with`, field assignment), method arguments and generic-constructor checks. Field types recurse (nested records compose) and cyclic record graphs are coinductive. Runtime stays nominal: values keep their record type for printing and equality (`Point3 == Point` remains a static type error), while field access and method calls use the static target type (a `Point3` value held in a `Point` binding runs `Point`'s method). Namespaced records work (`geo.Point3` used as `geo.Point`). Limits: fields only (methods on the value are irrelevant), generic record types are compared after erasure, and there is no coercion or value slicing. The bytecode IR performs no type checking of its own: it accepts programs the checker allows and preserves the same field and static-method dispatch at runtime (so unknown-method/arity errors still surface only at runtime)
- AST-based formatter for the current language (comments and multi-line strings preserved; idempotent; records/enums included; deterministic width wrapping at 88 columns by default, configurable via `fmt --width`, covering expressions, declarations and `fn`/control-flow headers)
- static type errors and static effect violations
- CLI `run`, `check`, `fmt`, `test`, `pkg`, `lsp`, `ir`

## Benchmark (reproducible, offline)

`scripts/bench.py` measures the existing parse/check/run pipeline without
modifying the interpreter, IR prototype, or CLI. It uses only the Python
standard library and never touches the network.

```bash
python3 scripts/bench.py --runs 5 --seed 0
python3 scripts/bench.py --runs 5 --json
```

What is measured (separately, so the numbers add up):

- `parse_ms` — lexer + parser only (`gamal2.parse`).
- `check_ms` — static checker on a pre-parsed AST (parse excluded).
- `run_ms` — tree-walking interpreter on a checked AST (parse/check excluded).
- IR (only for the documented IR subset) — `compile_ms` and `run_ms` are
  reported separately; `speedup` is interpreter `run` median / IR `run` median.
  Programs outside the IR subset are listed with the concrete
  `IRUnsupported` reason, not skipped or faked. Where IR runs, its output is
  compared against the interpreter's output (`outputs_match`).
- Startup/import — inside-child import times for `gamal2` and `gamal2+gama_ir`,
  plus cold Python process startup.
- Memory — `resource.ru_maxrss` from a fresh child after importing both
  modules (process high-water mark, not per-program memory; unavailable on
  platforms without `resource`).
- Formatter — end-to-end `gamal2.fmt_source` on a mixed sample.

Methodology: `--runs N` timed samples per measurement and `--warmup W` untimed
iterations; median/min/max (and raw samples in JSON). Program execution order is
shuffled with `--seed` (results are sorted by name); the same seed/arguments
produce the same structure and IR outputs. JSON includes `schema`, `tool`,
`runs`, `warmup`, `seed`, one entry per program, and explicit `notes`.

Limits (do not overclaim): the programs are small and are not a representative
workload or a general language-performance claim; timings are single-machine
micro-benchmarks and include CPython overhead; the IR is an opt-in prototype,
not the default backend; peak RSS is a whole-process high-water mark; and a
faster number here is not a conformance or correctness result. Use more runs
and a quiet machine for comparisons, and read medians rather than single
samples.

## Tests

```bash
python3 -m unittest discover -s tests -v   # 3561/3561
python3 gamal2.py doctor --json                # 8/8 checks
../../scripts/ci_local.sh                      # py_compile + tests + doctor + VS Code JSON/smoke
```

Conformance coverage: arithmetic/pipes (20 cases), type errors, effect
violations (including `sql.write`/`mail` stubs), HITL returns `Denied`,
proof/tamper, duplicate proof keys, optional HMAC proof signatures (`GAMA_L_PROOF_KEY`; `GAMA_L_REQUIRE_SIG=1` requires them),
imports/cycles/diamonds, multi-table SQLite schema checks, git/path package
dependencies, LSP completion/hover/definition/references/symbols/tokens/code actions/
rename/formatting/didChange, SPEC syntax aliases/defaults, loops/indexing,
records (construction/access/naming/equality/namespaces), Result/match, VS Code LSP client,
HTTP/local registry, AI connector, guarded SQL writes and SMTP mail, offline
`ask` = `Unavailable`, 11 examples, canonical `fmt` check/write, doctor, and
reproducible release metadata.

Conformance: see `CONFORMANCE.md` (SPEC 2.0 T1–T10: **PASS 10/10**, including optional cross-run proof ledger).

## Not implemented yet

- deployed/public package registry (the HTTP server is implemented and testable)
- external intent/lease registry with expiry/revocation (env-bound intent/lease receipts are implemented; there is no external registry)
- full expression-level/bidirectional type inference (return/effect inference and structural compatibility are implemented); higher-kinded bounds
- formatter remaining edges: a comment *before* a binary operator has no legal source position (the grammar only breaks after an operator), so the defensive renderer keeps it after the operator; comments in a commented `fn` effects set use source order (uncommented sets stay sorted); indivisible tokens longer than the width still overflow
- VS Code Marketplace signing/publishing (VSIX packaging is reproducible locally)
- publishing a built release by default: the release workflow has secret-gated,
  opt-in PyPI/Marketplace steps, but tag pushes only build and upload artifacts

The old v0.1 transpiler remains in `gama-lang/` for reference. Do not call this
full 2.0 until the remaining conformance tests and connectors are done.

## The vertical: a posting with a receipt

`examples/erp/` holds a working example rather than a promise: a SQLite fixture shaped like the
`kupdob` table, 17% PDV, one posting, and a receipt an auditor verifies in a separate process.

```bash
cd examples/erp && ./run.sh
# == run 1        27939.6  4749.73  32689.33
# == run 2 (same data: the same receipt, no new line)
# == ledger       1 receipt(s)
# == verify offline, different process
# ok: 1 receipts, chain intact, 0 bad
```

Change one amount in the fixture and the second run is refused
(`prove: duplicate key 'invoice.posted' with different value`) — the same posting cannot be made
twice with different numbers. That property comes from the language, not from the example.
