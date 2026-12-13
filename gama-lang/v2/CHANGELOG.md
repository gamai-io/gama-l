# Changelog

## 3.38.0 — 2026-12-13

- **`verify.html` now checks a time anchor too.** Drop a file and its `.ots` proof together and the page
  parses the OpenTimestamps proof in the tab: header, version, the file hash op, and the digest the proof
  carries — so a proof for a *different* file is reported as `FAIL` with both digests shown. Attestations are
  listed (calendar URIs while pending, block height once confirmed). The limit is on the page: the block
  header is not fetched, so it says "names block N", never "Bitcoin confirmed it".
- Two formats cost a bug each to learn, and both are noted in the code: the OTS header is 31 bytes (the
  magic ends with `bf 89 e2 e8 84 e8 92 94`, not at `Proof\x00`), and an attestation payload is wrapped
  twice — an outer varbytes around an inner varbytes of the URI.
- **Wrong file, clear error.** `receipt close` on a journal, and `receipt journal-post` on a receipts ledger,
  used to produce "record 1 does not hash to its own digest" — which reads like corruption. They now say
  `close_wrong_ledger` and `journal_wrong_file`, with the command that does work; both are in `--explain`.
  Tests fail on the old code.


## 3.37.1 — 2026-12-13

- Every release now anchors its own digests in Bitcoin: the `sign` job writes `SHA256SUMS`, stamps it with
  OpenTimestamps and publishes `SHA256SUMS` + `.ots` next to the cosign bundles. Three independent records for
  the same bytes — PEP 740 provenance, Sigstore log, Bitcoin block — and the third one does not depend on
  GitHub, Sigstore, or us being reachable.


## 3.37.0 — 2026-12-13

- **`receipt ots` / `receipt ots-verify`: a time anchor nobody administers.** The ledger head is written to a
  one-screen head file and submitted to the public OpenTimestamps calendars; the returned `.ots` proof is
  checked for what it proves *now*. A fresh proof is pending (exit 3), a confirmed one names the Bitcoin
  block (exit 0), and a missing target or a broken proof is exit 1 — `ots` itself exits 0 in several of
  those cases, so the states are parsed from its words, not from its exit code.
- Together with `receipt timestamp` (RFC 3161 TSA) this gives two independent external anchors: one that a
  company signs, one that a public log records. Neither is called "verified" until the words say so.


## 3.36.4 — 2026-12-13

- **Keyless Sigstore signing of the release files** (`cosign sign-blob` with GitHub OIDC), in a `sign` job
  that runs *after* publish. A second, independent attestation next to PEP 740 provenance: different
  log, different verifier, same bytes. If signing fails the run is red, but a wheel that provenance
  already covers is not withheld.


## 3.36.3 — 2026-12-13

- The SBOM lives next to the wheel in the build artifact but must not be uploaded to PyPI: the publish job
  now removes `dist/*.cdx.json` first (`InvalidDistribution: Unknown distribution` came from exactly that).
  Third try, and the first one where the SBOM exists without breaking the release.


## 3.36.2 — 2026-12-13

- Fix the SBOM step in the release workflow: the job runs with `working-directory: gama-lang/v2`, so the
  path must be `tools/sbom.py`, not the repo-relative one (the first attempt failed with a doubled path and
  published nothing).


## 3.36.1 — 2026-12-13

- **CycloneDX SBOM** (`tools/sbom.py`) generated in the release workflow next to the wheel: one component,
  its SHA-256, Apache-2.0, and `dependencies: none (standard library only)`. A short true bill beats a
  long invented one. Tested that the hash names the wheel that exists.


## 3.36.0 — 2026-12-13

- **`receipt timestamp` / `receipt timestamp-verify`**: the ledger head goes to an RFC 3161 Time-Stamp
  Authority and its signed reply is stored with the anchor (`gama_timestamp.py`). The request DER is built
  in-process (no `openssl` needed to ask), the reply is parsed for status and `gen_time`, and verification
  is offline: the stored reply must hash to the stored digest, grant, and name the same time.
- The limit is stated where it belongs: a reply carries the TSA's own certificate, so verifying against
  that chain proves the token is self-consistent, not that the TSA is the one you expected. Pin the
  certificate with `--tsa-fingerprint` for that. A network test is marked skipped rather than faked.


## 3.35.0 — 2026-12-13

- **`spec/GAMAB-1.md`** — the reviewer bundle written down: members, the six checks a verifier must
  perform, the `gama-l.jcs1` rule, and what a verified bundle does not prove.
- **`spec/verify_gamab.py`** — a second verifier, standard library only, written against the document
  instead of against the code; Ed25519 is checked only if `cryptography` is installed, and the result
  says `signature_not_checked` rather than pretending. `tests/test_gamab_spec.py` builds a bundle with
  `gama_pack` and requires both verifiers to accept it and to reject the same tampered file.


## 3.34.4 — 2026-12-13

- **ORCID 0009-0007-2572-9841** added to the package metadata, the README and a new `CITATION.cff`, so the
  work has one persistent author identity instead of a name that can collide. OpenAlex had 24 of our Zenodo
  records under a person id with no ORCID attached; this is the handle that fixes that mapping over time.


## 3.34.3 — 2026-12-12

- **`docs/RELEASE.md`**: the rule we learned the hard way — publish through the tag, never with `twine`;
  a token upload carries no PEP 740 provenance and PyPI files are immutable, so the gap stays. Includes the
  two-command check, and what to do when the publish job says the file already exists.


## 3.34.2 — 2026-12-12

- Republished through the release workflow instead of `twine`, so the wheel carries **PEP 740
  provenance** again. 3.33.1 through 3.34.1 were uploaded by token from this machine and show
  `provenance 404` on PyPI; the code is identical, the attestation is not. The other packages
  (`gama-decision-os`, `gama-mandate`, `proofgate-runtime`, `sigil-profile`, `gama-agent`) were always
  published by CI and keep provenance 200.


## 3.34.1 — 2026-12-12

- "Prior art, cited" now names the two works that precede us: arXiv:2606.04104 (Wang, 2026, 20 citations)
  and Figurelli (Zenodo, 2025, doi:10.5281/zenodo.18012317). Both describe proof-carrying agent actions;
  the difference we claim is narrower and stays the same — the receipt is produced by the language's own
  execution, with closing, journal and period lock as operations.


## 3.34.0 — 2026-12-12

- **`docs/data-and-trust.md`**: every control in one table — file, function, what it does, whether it is
  enforced or opt-in, and the test that holds it — plus a "known limits" table that says what a receipt
  does not prove. The shape is borrowed from We Lock AI's Lumos; the anti-rot guard is ours:
  `tests/test_data_and_trust.py` fails if a file or a test named on the page disappears, or if a row loses
  its columns.


## 3.33.3 — 2026-12-12

- README gains "Independently listed": NodeKya (grade A, 100/100), Glama (`gama-fastpath`), and
  `opensiro/vsm-harness-index` (`gamai-trust-layer-rush`, included), with the honest note that none of
  them runs the code and their versions lag (NodeKya still says 1.13.0 while PyPI is 3.3.0).


## 3.33.2 — 2026-12-11

- **PyPI summary no longer says "GAMA-L 2.0"** — it was the first line a stranger read, and it was two
  major versions behind. It now describes what the package does.
- **README example pointed at `https://example.com/lib.git`** (a 404); it now points at a real-shaped
  placeholder.
- **Prior art cited**: Kadyrbek & Mansurova, *Proof carrying agent actions enable verifiable licensing of
  language model tool use*, Scientific Reports 2026, doi:10.1038/s41598-026-74900-x. Published before our
  first DOI and not citing us; a reader will find it first, so the README says how we differ.


## 3.33.1 — 2026-12-11

- **Fix: `receipt bundle` crashed with `UnboundLocalError`** when the ledger had no money receipts —
  `gama_close` was imported in a different branch, so the exception handler referenced a name that was
  never bound. It now refuses with `close_not_amount: receipt … has no amount/currency`. Found by
  running the demo against the installed 3.33.0, not by reading the code.


## 3.33.0 — 2026-12-09

- **GOST R 34.10-2012 verification** (`gama_gost.verify`, `verify_e`), over the curve and parameters
  of the RFC 7091 test example, with Streebog-256 as the hash. Every number in the RFC's example is
  reproduced: `k*P` equals the published `C`, `d*P` equals the published `Q`, `v`, `z1`, `z2` match,
  and the published `(r, s)` verifies — while a signature with one bit flipped does not.
- **`sigalg` knows the name**: `receipt sigalg verify --alg gost-2012-256` now works, so the scheme
  registry no longer has a name without an implementation.
- Honest limits: the parameters are the RFC's test set, not the `id-tc26-gost-3410-12-256` sets used
  in production; `verify(message)` reduces the Streebog digest as a big-endian integer modulo q (that
  convention is stated in the docstring); nothing here signs, and no receipt is signed with GOST.


## 3.32.1 — 2026-12-08

- **Fix: Streebog padding order.** 3.32.0 wrote `0x01` before the zeros; RFC 6986 section 9 says
  `0^(511-|M|) || 1 || M`, so the zeros come first. The RFC's first example is 63 bytes long, which is
  the one length where the two orders coincide — it passed, and every other length was wrong. Found by
  adding the RFC's second example (72 bytes, two blocks); both vectors now pass.
- Empty input now hashes to `bbe19c8d…`, not the value 3.32.0 produced. No user of 3.32.0 existed.


## 3.32.0 — 2026-12-08

- **Streebog (`gama_gost.streebog256`)**: GOST R 34.11-2012, 256-bit digest. The Pi substitution, Tau
  permutation, A matrix and twelve C constants are transcribed from RFC 6986 sections 6.2–6.5, and the
  test is the RFC's own informative example (section 10.1) — `M1` hashes to
  `00557be5e584fd52a449b16b0251d05d27f94ab76cbaa6da890b59d8ef1e159d`. The first run matched, which is
  the only reason this is in the changelog at all.
- This is the hash half of `sig_alg: gost-2012-256`. The signature half (curve
  `id-tc26-gost-3410-12-256`, RFC 7091 verification) is **not** implemented, and nothing in the receipt
  format accepts that name yet.


## 3.31.0 — 2026-12-08

- **`POST /merge`** on `gama-l serve`: `{ledger, b, out, proof?}` merges two copies over HTTP using the
  same rule as the CLI — only when one is an extension of the other, refusing `merge_diverged` or
  `merge_hash_mismatch` otherwise, and writing the proof when a path is given. A refusal is HTTP 200
  with `ok: false`, because it is an answer, not a transport failure.
- This closes the last item on the roadmap the four agents and two sisters produced; the leftovers are
  GOST 34.10-2012 (needs RFC 6986 vectors) and the first external user.


## 3.30.3 — 2026-12-08

- **Removed `gama-os/`.** Both sisters' review said the same thing: a 36 KB kiosk installer described
  as an "OS product line" costs credibility and adds nothing to the product. It stays in git history;
  the README, `REVIEW.md`, `AGENTS.md` and the "what is where" report no longer mention it.
- The README no longer says receipts are "HMAC, not public-key signatures": they have been Ed25519
  since 3.0.0, with HMAC kept for older ledgers. Three places said otherwise.


## 3.30.2 — 2026-12-08

- `attest-run` gains a `gate` input (`required` by default, `off` to proceed without the decision
  gate). The dogfood job in `ci.yml` sets `gate: off` because the runner has no `gama-decision-os`
  install; the receipt then contains `decision: allow` with the reason `gate disabled`, so the choice
  is visible in the artefact rather than assumed. The first dogfood run failed with
  `FileNotFoundError: '.gama/ci.jsonl'` — that is what a missing gate looks like from the outside.


## 3.30.1 — 2026-12-08

- **Dogfood:** `ci.yml` gains an `attest` job that runs one test file through
  `./.github/actions/attest-run`, then verifies and audits the ledger it wrote and prints the tool and
  exit code from the receipt. An action nobody uses in its own repository is a claim without an
  example.


## 3.30.0 — 2026-12-08

- **`.github/actions/attest-run`**: a composite action that runs a command under `receipt run-wrap`,
  writes the receipt ledger, verifies it, anchors it, uploads both as an artifact and prints the head
  in the job summary. Outputs `head` and `exit`. The step exits with the command's own exit code
  (read from the wrapper's JSON, not from the wrapper's own status), and a failed command still leaves
  its receipt — a failed run is the one you most want a record of.
- The action's shell block is executed in the test suite against a stand-in `gama-l` on `PATH`, so the
  YAML is not just parsed: success, failure (exit 3 propagates) and signing are each run.
- `docs/GITHUB_ACTION.md` says plainly what the artifact proves and what it does not.


## 3.29.0 — 2026-12-08

- **Journal, ledger and period lock** (`gama_journal`): `receipt journal-post J ENTRY.json` appends a
  balanced entry — one side per line, debits equal credits, decimals within the currency — numbered
  `YYYYMM-NNNN` and chained to the previous entry. `receipt journal-balance J [--period]` computes the
  trial balance from the journal (not from the receipts), `receipt journal-check J [--explain]` verifies
  the chain, the numbering and every entry's balance, and `receipt journal-gm J` writes the journal as
  `prove` statements so the same facts also live in the receipt chain.
- **`receipt journal-lock J --period 2026-12 [--key]`**: writes `<journal>.locks.jsonl` naming the
  period, the entry count and the head it covered (signed when a key is given). After that, an entry
  dated inside the period is refused with `period_locked` and the journal is not touched — a lock that
  only warned would be a suggestion, not a control.


## 3.28.1 — 2026-12-08

- Fix: `verify.html` was copied into `gama_l_docs/` but the wheel's package data listed only
  `*.md` and `*.txt`, so the page was not shipped — found by installing 3.28.0 and looking for the
  file instead of trusting the build. `*.html` is now included.


## 3.28.0 — 2026-12-08

- **`docs/verify.html`** (shipped as `gama_l_docs/verify.html`): one static page that verifies a
  `.gamab` in the browser with no server, no install and no network. It unpacks the zip in JS
  (`DecompressionStream`), checks each file against the manifest, recomputes every receipt hash and
  `prev` link, recomputes `close_id` from the canonical body, adds the per-account totals, and
  verifies the Ed25519 signature through WebCrypto. A browser without Ed25519 support reports the
  signature as `SKIP` with the reason instead of pretending.
- Tested with Playwright against headless Chromium: a good bundle passes ten checks; a one-byte change
  in `receipts.jsonl` fails `manifest` and `receipt hashes`; a file that is not a zip fails at `bundle`.
  CI skips this test when Playwright is not installed — that is stated, not hidden.


## 3.27.1 — 2026-12-08

- Fix a test that only failed on Python 3.10: `test_a_denied_call_never_runs` set an environment
  variable and hoped the stub gate would read it. It now injects a fake `gama_guard` module, which is
  what `_gate` actually imports, so the refusal is tested the same way on every version. No runtime
  change.


## 3.27.0 — 2026-12-08

- **`receipt run-wrap --tool NAME -- COMMAND ...`** (`gama_wrap`, `gama_wrap.wrap()`): runs any command
  and writes a chained receipt with `argv_sha256`, exit code, `stdout_sha256`, `stderr_sha256`,
  duration, the gate's decision and approver. Arguments are hashed, never stored — the ledger does not
  become a copy of everything a tool saw. The gate runs **before** the command: a denied call is
  refused and nothing is executed or written (`wrap_denied`).
- **MCP tool `gama_wrap`**: the same for any MCP client, restricted to absolute paths listed in
  `GAMA_MCP_WRAP_ALLOW` (`pathsep`-separated). Without the variable, or for a binary outside it, the
  answer is `E_WRAP_NOT_ALLOWED` — an MCP server that runs whatever a client names is a remote shell.
- `GAMA_L_WRAP_GATE=0` (or `GAMA_L_GUARD=0`) records a decision of `allow` with the reason
  "gate disabled", so turning the gate off is visible in the receipt instead of invisible.


## 3.26.0 — 2026-12-08

- **`receipt import-csv EXPORT.csv --map MAP.json [--out prog.gm] [--json]`** (`gama_import`): reads an
  ERP export with the dialect given as an argument — `delimiter`, `decimal`, `thousands`, `header`,
  `currency`, and `columns` by title or index. `1.234,56` and `1,234.56` are the same number because
  the map says so, and the two dialects of one export close to the same `accounts_digest` (tested
  end-to-end). Parentheses and signs are negative. Output is a `.gm` program of `prove` statements, so
  the hashes are produced by the interpreter and not by the importer.
- Refusals with stable codes: `close_not_amount` (with the line number), `close_unbalanced` (debits
  and credits must cancel — no rounding plug), `close_mixed_currency`, `import_bad_map`,
  `import_empty`.
- `--explain` for `file_changed` now names `verify-bundle` as well as `close-pack-verify`.


## 3.25.0 — 2026-12-08

- **`receipt bundle LEDGER --out review.gamab [--key] [--period|--from/--to] [--witness]
  [--documents]`**: one reproducible zip (fixed 1980 timestamps, so the same inputs give the same
  bytes) holding `close.json`, `receipts.jsonl`, `manifest.json`, a plain `README.txt` and optionally
  `witness.json` / `documents.jsonl`. A reviewer is emailed a file, not a directory tree.
- **`receipt verify-bundle FILE [--pubkey] [--require-signature] [--explain]`**: unpacks into a temp
  directory, refuses any member that is not on the list (`unexpected_file`), refuses anything over
  64 MB, and runs the same package verification — `file_changed`, `total_mismatch`, `bad_signature`,
  `wrong_signer`. `--require-signature` fails an unsigned bundle.


## 3.24.0 — 2026-12-08

- **An allowed tool call is now a receipt, not a log line.** `_refusal_receipt` covered the denied
  path; the approved path only wrote `trace_event("guard")`, so anyone editing the log could add an
  approval nobody gave. Both sides now enter the same chain: `allowed_<tool>_<args8>` carries the
  decision, tier, reason, `args_sha256` and the signed `decision_record` when a key is configured.
- **A bypass is recorded as a bypass.** `GAMA_L_ASSUME_APPROVED=1` on an `ask` verdict sets
  `approver: "unrecorded"` and `assumed: true` (or the name from `GAMA_L_APPROVED_BY`), instead of
  returning a verdict that looks like a normal allow.


## 3.23.0 — 2026-12-08

- **Delegations are enforced before execution.** `GAMA_L_DELEGATION=FILE` (or `a.json,b.json` for a
  root..leaf chain) and optional `GAMA_L_DELEGATION_REVOCATIONS=FILE` make `run` verify the chain —
  signature, expiry, revocation, and that each hop narrows — and refuse with `delegation_invalid`,
  `delegation_expired`, `delegation_revoked` or `delegation_unreadable` **before a single receipt is
  written**. A check performed after the fact is an audit finding, not a control.
- **`receipt revoke --key SEED --delegation D [--reason TEXT]`** signs `gama-l.revocation/1` naming the
  delegation's claim digest, so withdrawing authority does not mean editing a signed object.
  `receipt check-delegation --revocations FILE` reports `revoked`, and `gama_authority.load_revocations`
  accepts a JSON object, an array or JSONL — the three shapes people actually store.


## 3.22.0 — 2026-12-08

- **`receipt close-cover DIR`**: a directory of `close*.json` files is accepted as well as an explicit
  list, so the coverage check fits a cron job that drops one closing per month.
- `sister run --merge [--merge-with SISTER]` (tooling): a fan-out now also writes `merged.md`, and
  with `--merge-with claude` asks that sister to synthesise one answer from the others, keeping every
  supported claim and marking disagreements.


## 3.21.0 — 2026-12-08

- **SM3 (`gama_sm2.sm3`)** — the GB/T 32905 digest, checked against the two standard vectors
  (`"abc"` and the empty string) and against block-boundary lengths.
- **SM2 verification (`gama_sm2.verify`)** — GB/T 32918 / GM/T 0003, default user id
  `1234567812345678`, accepting a raw `04||X||Y` point or an SPKI ending in one, and a DER
  `SEQUENCE{r,s}` or raw `r||s`. Tested against signatures produced by OpenSSL 3.0 with and without
  an explicit `distid`, so the test is not our implementation agreeing with itself.
- **`gama-l receipt sigalg list|verify`** — a registry (`gama_sigalg`) with `ed25519` and `sm2-sm3`,
  so a document that names a scheme either has an implementation here or is refused with
  `unknown sig_alg`.
- **Verification only.** No key handling and no signing: receipts still sign with Ed25519, and SM2 is
  for checking signatures made elsewhere (fiscal and government documents).


## 3.20.1 — 2026-12-08

- **`receipt merge` refuses a copy whose records do not hash to themselves** (`merge_hash_mismatch`
  with the side and index). Before, an edited record whose stored `sha256` had been left alone looked
  identical to its twin, and the merge carried the bad record forward — found by trying the refusal
  case against the installed wheel rather than the source tree.


## 3.20.0 — 2026-12-08

- **`receipt merge A B --out C [--proof P] [--key SEED]`**: merges two copies when one is an extension
  of the other (identical hashes up to the shorter length), writes the longer ledger and a
  `gama-l.merge/1` proof naming `base_head`, `head_a`, `head_b`, `merged_head`, `merged_count`, which
  side was taken, and — with a key — an Ed25519 signature. Diverged copies are refused with
  `merge_diverged` and `first_divergence`; nothing is written.
- **`receipt merge-verify PROOF --ledger C [--pubkey FILE]`**: checks the merged ledger against the
  proof (`merged_head_mismatch`, `merged_count_mismatch`, `bad_signature`, `wrong_signer`).


## 3.19.0 — 2026-12-08

- **`receipt close-cover CLOSE... [--explain]`**: given a set of closings, reports which records they
  cover, the gaps between them (`{"after": 1, "before": 3, "missing": 1}`), the overlaps, and a
  `prev_close` that does not name the close before it (`broken_close_chain`). A ledger can be closed
  in three tidy months with a fourth missing, and the totals alone will never say so.


## 3.18.0 — 2026-12-08

- **`--period YYYY-MM`** on `receipt close` and `receipt close-csv`: the range is the receipts whose
  `ts` falls in that month (UTC). The selected records must be consecutive; `close_period_not_contiguous`
  refuses a month that would be closed around a hole, `close_no_timestamp` refuses a record that
  cannot be placed at all, and `--period` together with `--from/--to` is an error rather than a guess.
  The period is recorded in the closing (`"period": "2026-12"`).


## 3.17.0 — 2026-12-08

- **`receipt diff A B [--explain]`**: compares two ledgers hash by hash and reports `common_prefix`,
  `length_a`/`length_b`, `first_divergence` (only when one side edited a record rather than extended
  or cut the other), and the records present on only one side. Exit code 0 when identical, 1 when not.
  `--explain` adds `diverged` / `only_in_a` / `only_in_b` sentences.


## 3.16.0 — 2026-12-08

- **`receipt close-csv LEDGER [--from N] [--to N] [--out FILE]`**: the closing as
  `account,currency,count,total` rows, sorted, with a `TOTAL` row only when the period holds one
  currency. Two currencies across accounts means no grand total, because a total over BAM and EUR is
  the arithmetic this module refuses everywhere else. Account names containing a comma or a quote are
  escaped.
- **`POST /pack`** on `gama-l serve`: writes the reviewer package for a ledger and returns its
  manifest. Like `/close`, it does **not** sign — a key stays where the key lives.


## 3.15.0 — 2026-12-08

- **`--explain`** on `receipt verify`, `audit`, `close-verify`, `doc-chain` and `close-pack-verify`:
  each failure is printed as `code: what was checked and what failed  ->  the command that settles
  it`, followed by the usual JSON. Codes are matched by shape where they carry an index or a count
  (`cosig_1:bad_signature`, `need_4_signers`), and a code with no recorded explanation says so rather
  than guessing. A guard test fails if a code the modules emit has no explanation.


## 3.14.0 — 2026-12-08

- **`receipt close-pack LEDGER --out DIR [--key SEED] [--witness FILE]`**: a reviewer package —
  `close.json` (signed when a key is given), `receipts.jsonl` (exactly the receipts the closing
  sums), `manifest.json` (sha256 and byte size of each file, plus the `close_id`) and optionally
  `witness.json`.
- **`receipt close-pack-verify DIR [--pubkey FILE]`**: checks each file against the manifest,
  recomputes the closing from `receipts.jsonl` alone (`head`, `count`, `records_digest`,
  `accounts_digest`, `total`, `first_prev`), verifies the closing digest and signature, and checks an
  included witness. Works on a package that was moved: the test renames the directory before
  verifying. `close_id` is deliberately not recomputed — it covers the original timestamp, and a
  verifier that pretends to reproduce it is lying about what it checked.


## 3.13.0 — 2026-12-08

- **`receipt doc-qr DOC --key SEED` / `receipt doc-scan PAYLOAD [--pubkey FILE]`**: one fiscal
  document becomes a 376-character TLV blob carrying `doc_id`, `pih`, key id, Ed25519 signature over
  `doc_id|pih`, timestamp, and `total`/`currency` when present. Same tags as the ledger QR, so one
  scanner reads both; tag 1 is a document id here and a ledger head there, which the verifier's
  `kind: "document"` states explicitly. Without `--pubkey` the scan reports
  `signature_checked: false` and says so on stderr.
- `sister run` (tooling, not the package): one command asks up to `SISTER_TASKS` available sisters the
  same question in parallel, writes each answer to its own file, logs one line per sister, and prints
  a summary — measured 2/2 answered in 20.8 s.


## 3.12.1 — 2026-12-08

- Fix: `receipt witness-check` read an argument that only `receipt publish` has (`--yes`) and crashed
  with `AttributeError` when the ledger did not match. It now returns exit code 1 on a mismatch and 0
  on a match, and a CLI test covers the shortened-ledger path that the unit tests had missed.


## 3.12.0 — 2026-12-08

- **`receipt publish LEDGER --to URL --key SEED [--yes]`**: builds the witness payload (`scheme`,
  `head`, `count`, `at`, `key_id`, `public_key`, Ed25519 signature over `head|count`) and *prints it*
  without sending unless `--yes` is passed. A dry run says `sent: false` and exits 0; a refused POST
  is `WitnessError`, not a silent success.
- **`receipt witness-check WITNESS --ledger L [--pubkey FILE]`**: compares a stored witness answer
  with the ledger and reports `head_mismatch`, `count_mismatch`, `bad_signature`, `wrong_signer`.
  This is the check that catches a ledger shortened after the fact — the one failure a hash chain
  cannot see by itself.


## 3.11.0 — 2026-12-08

- **`POST /close` and `POST /audit`** on `gama-l serve`, so an agent that is not Python can close a
  ledger and check it without the CLI. `/close` returns `{"ok": true, "close": {...}}` — the closing
  body is hashed exactly as built, so `close_id` stays verifiable; `/audit` returns the same
  `audit_file` verdict the CLI prints.
- Callers can supply `from`, `to` and `previous` on `/close`, so a service can keep its own closing
  chain. Refusals (missing ledger, receipt without an amount, mixed currency) come back as
  `{"ok": false, "error": ..., "code": ...}` with HTTP 200 — a refusal is an answer.
- **No endpoint signs.** A service that signs with whatever key path a request names is a service
  that signs with any key on the box; signing stays on the CLI where the key lives.


## 3.10.0 — 2026-12-08

`gama-l close` — the trial balance over a receipt chain, designed from a review by both sisters
(claude and codex answered independently; their agreed field list is what shipped).

- `receipt close LEDGER [--from N] [--to N] [--previous CLOSE] [--key SEED]` recomputes every hash
  and every `prev` link, then emits `gama-l.close/1`: `from_index`/`to_index`, `count`, `first_prev`,
  `head`, `records_digest` (sha256 over the record hashes in order), `accounts`, `accounts_digest`,
  `total`, `prev_close` and a `close_id` over the canonical body. With a key it is Ed25519-signed.
- `receipt close-verify CLOSE --ledger L [--pubkey FILE]` recomputes the window from the ledger and
  reports `head_mismatch`, `records_digest_mismatch`, `accounts_digest_mismatch`, `total_mismatch`,
  `close_id_mismatch`, `bad_signature`, `wrong_signer`.
- Refused rather than guessed: `close_not_amount` (a receipt with no `amount`/`currency`),
  `close_float_amount` (a float/int/bool where a decimal string belongs), `close_scale` (more
  decimals than ISO 4217 allows), `close_mixed_currency`, `close_unknown_currency`,
  `close_chain_broken`, `close_hash_mismatch`, `close_gap` (a closing that does not continue the
  previous one), `close_prev_mismatch`, `close_empty_period`, `close_range_outside`.
- The docs sentence, as the sisters insisted: a closing proves the named receipts existed,
  were unaltered, and total to the stated amounts — it is not an audit opinion and it cannot see a
  receipt that was never written.


## 3.9.1 — 2026-12-07

Both remaining findings from the external review of 3.8.0:

- **`receipt cosign` signs the hash the record should have, not the one it carries.** A record whose
  stored `sha256` had been edited could previously get that edited value countersigned; now the
  signature is over `record_hash(rec)`, so the tampering is reported as `hash_mismatch` even with two
  signatures present.
- **`gama_authority` uses the named canonical scheme** (`gama-l.jcs1` via `gama_canon`) instead of its
  own `json.dumps` sort, so a delegation and a fiscal document sort keys by the same rule. The
  receipt envelope keeps its pinned canonicaliser — changing it would change the hash of every
  ledger already written — and now says so in the docstring.


## 3.9.0 — 2026-12-07

Three defects found by an external review of 3.8.0, and one addition:

- **`receipt scan` no longer implies a signature check it did not do.** `gama_qr.verify()` returned
  `ok: true` for any well-formed blob while its docstring said it checked the signer. It now returns
  `signature_checked: false` and the CLI prints a note unless `--pubkey` is given; with a key the
  signature and the key id are checked, and a blob signed by someone else fails (`wrong_signer` case).
- **`gama_fiscal.doc_id` refuses to re-position a document.** It used to ignore a document's own
  `pih` and inject the given parent; a document that already names a different parent is now
  refused, so one document cannot have two positions and two ids.
- **`gama_authority.verify` binds `key_id` to `public_key`** (`key_id_mismatch`), so a record cannot
  claim an identity it did not sign with.
- **`receipt check-delegation --chain root,middle,...`** verifies every hop's signature and that each
  hop narrows its predecessor (`hop_2:amount_widened`), because checking only the leaf lets a
  widening hide in a hop nobody reads.


## 3.8.0 — 2026-12-07

- **Fiscal document chain** (`gama_fiscal`, profile `gama-l.invoice/1`): `receipt doc-chain FILE
  [--seal OUT]` gives every document a `pih` (the previous document id, 64 zeros for the first) and
  a `doc_id` = digest of the canonical document *including* `pih`, then verifies the chain and
  reports `doc_id_mismatch`, `broken_chain`, `doc_id_reused`, `number_reused`. `receipt doc-digest`
  digests one document. It is the shape that CFDI (`uuid`), NF-e (44-digit key), ZATCA (PIH) and ETA
  (`uuid = hash(canonical + previous uuid)`) share; it is **not** a claim of compliance with any of
  them — those need a registered provider's signature and schema, which this does not have.


## 3.7.0 — 2026-12-07

- **`gama-l check FILE --contracts [--assume NAME=LO..HI]`**: interval analysis over `requires` /
  `ensures` clauses, now wired into the checker. Each clause is `proven`, `refuted` (no value of the
  assumed ranges satisfies it — a bug) or `unknown`; only a refutation fails the command. `--json-errors`
  returns the same findings. The assumptions are supplied by the caller on purpose: the source says
  `n: Int`, not `1..10`, and a tool that guessed the range would be inventing its own premise.


## 3.6.0 — 2026-12-07

- **Signed authority with a scope** (`gama_authority`): `receipt delegate --key SEED --subject NAME
  --max-amount 500 --currency BAM --tools pay,lookup --expires 2027-01-31` emits a signed record
  (`gama-l.authority/1`, Ed25519, key id derived from the key). `receipt check-delegation FILE
  [--parent FILE] [--pubkey FILE]` verifies the signature, the expiry, an optional pinned signer,
  and — against a parent — that the child never widens it: `amount_widened`, `tools_widened`,
  `expiry_extended`, `currency_changed`. A delegation may narrow, never widen.


## 3.5.0 — 2026-12-07

- **`gama-l receipt qr LEDGER --key SEED`** emits a base64 TLV blob (head, count, key id, Ed25519
  signature over `head|count`, timestamp) that fits in a QR code; **`receipt scan PAYLOAD
  --pubkey FILE`** verifies it offline, with no JSON parser on the scanner side. The shape follows
  what fiscal systems (ZATCA, ETA, KRA) put in a QR code; the difference is that ours is signed over
  the ledger head, so it cannot be minted from the ledger alone.


## 3.4.0 — 2026-12-07

- **Dual control on a receipt**: `gama-l receipt cosign LEDGER --key approver.key --role approver`
  adds a second Ed25519 signature over the same hash without touching it, and
  `receipt verify --require-signers N` fails unless N distinct valid signatures are present. A
  tampered second signature reports `cosig_N:bad_signature`; signing twice with the same key adds
  nothing.


## 3.3.0 — 2026-12-07

- **A named canonical form** (`gama_canon`): `canon(x)` and `doc_digest(x, scheme?)` implement
  `gama-l.jcs1` — sorted keys, no whitespace, `-0` as `0`, NaN/Infinity refused, unicode not
  escaped. The scheme name is inside the digest, so a document digest cannot be reused as a key
  thumbprint.
- **`gama-l receipt anchor LEDGER --out head.json`**: writes `{head, count, at}`; `receipt audit
  --anchor` then reports `head_changed` / `truncated` when a ledger is shortened.


## 3.2.1 — 2026-12-07

- `vat_lines` records `vat_method: per_line | aggregate` next to the amounts, so the one-cent
  difference between the two is a stated choice rather than an accident. The docs say plainly that a
  receipt proves the bytes were not altered, not that the arithmetic was right.


## 3.2.0 — 2026-12-07

- **`gama-l receipt audit LEDGER [--anchor FILE]`**: checks every hash and `prev` link, then the
  anchored `{head, count}`. A record removed from the middle breaks the chain; a shortened tail
  reports `head_changed` and `truncated`. Sequence numbers were prototyped and dropped: putting
  them in the hash invalidates every published vector, and outside it they prove nothing that the
  anchor does not.


## 3.1.0 — 2026-12-07

- **Money with an explicit rounding rule** (`gama_money`): ISO 4217 minor units (JPY 0, KWD 3,
  CLF 4, the rest 2), `half_even` by default and `half_up`/`down`/`up`/`floor` on request.
  `vat(net, 0.17)` returns a record with `net/vat/gross/currency/rounding`; `vat_lines(...)`
  records whether VAT was rounded per line or on the total — the two differ by a cent on purpose.
  `parse_money` reads both "1.234,56" and "1,234.56"; `fmt_money` always names the currency.
- The 17% example still gives 4749.73 / 32689.33, now with the rule attached to the number.


## 3.0.1 — 2026-12-07

- Receipts are signed only when a key is configured explicitly (`GAMA_L_PROOF_KEY_FILE`, or
  `GAMA_L_PROOF_SIGN=1` which generates one). A stray `.gama/receipt.key` in a checkout no longer
  changes how a ledger is written or verified, which had made two parity tests dependent on the
  working directory.


## 3.0.0 — 2026-12-07

Public-key receipts, and gate decisions you can audit.

- **Ed25519 receipts**: `gama-l receipt keygen .gama/receipt.key` writes a seed and its public key;
  while a key exists (or `GAMA_L_PROOF_SIGN=1`), every `prove` carries `sig_alg`, `public_key` and a
  signature over the same bytes the hash covers. `receipt verify` checks it, `--require-signature`
  demands it, and `GAMA_L_PROOF_PUBKEY` refuses a different signer. Old HMAC and unsigned ledgers
  keep verifying unchanged.
- **Signed gate decisions** (`gama_policy`): a refusal receipt now embeds a canonical decision record
  (`tool`, `args_sha256`, `decision`, `tier`, `rule_id`, `reason`, `policy_sha256`, `at`) which can
  be signed with the same key and replayed against the same rule set.
- **Static contract analysis** (`gama_static`): interval arithmetic over literals and ranged
  parameters decides simple `requires`/`ensures` clauses as proven/refuted/unknown, without a solver.
  It ships as a verified module; wiring it into `check` is the next step and is called out as such.
- Suite: 3754 tests.


## 2.13.3 — 2026-12-07

- `docs/demo-agent.sh` (a real model: typed inference, the agent loop under the gate, a refusal that
  leaves a receipt) with its transcript `docs/demo-agent.png`, and `docs/WHAT_IS_GAMA_L.md`, the
  one-page explanation of what the language is and is not.


## 2.13.2 — 2026-12-07

- Documentation only: the PyPI page now points at `docs/demo.sh` and its transcript as well.


## 2.13.1 — 2026-12-07

- `docs/demo.sh`: the whole product in about a minute, offline — test, debugger, receipt, tamper,
  audit bundle with a rerun. The transcript is `docs/demo-all.png` and it sits at the top of the
  README.


## 2.13.0 — 2026-12-07

- **`gama-l debug FILE --break 12`**: breakpoints by line, `s` step, `c` continue, `p EXPR`,
  `l` locals, `b LINE`, `q`; `--step` stops before the first statement and `--commands FILE`
  scripts a session so the debugger itself can be tested.
- **Hosted registry fetch**: `gama-l pkg fetch URL NAME "constraint" --dest DIR` reads `index.json`
  over HTTP(S), resolves the constraint, verifies the tarball's sha256 before extracting, and
  refuses absolute or `..` members. Registry entries may now carry `tarball` + `sha256` instead of
  `git`.


## 2.12.1 — 2026-12-07

- `gama_semver` and `gama_attest` were missing from `py-modules`, so a wheel installed from PyPI
  could not resolve a version constraint or grade an attestation. Both are packaged now, and
  `tests/test_packaging_modules.py` fails if any runtime module is left out again.


## 2.12.0 — 2026-12-07

- **Semver constraints in the package manager**: `^1.2`, `~1.2.3`, `>=1.1,<2`, `1.2.*`, `*` and
  exact versions. A registry entry may list a `versions` object; resolution picks the highest that
  satisfies the constraint and names what was available when nothing does. Single-version
  registries behave exactly as before.


## 2.11.0 — 2026-12-07

- **Proof of what was refused**: a denied tool call now leaves a chained receipt
  (`refused_<tool>_<args sha>`) with the decision, tier and reason, next to the trace event.
  `receipt verify` checks it like any other receipt, so an audit shows what ran *and* what was
  stopped.
- **Assertions in the language**: `assert(cond, message?)` and `expect_eq(a, b)` count themselves;
  `gama-l test case.gm` runs a `.gm` file as a test, prints `N assertion(s), M failed check(s)` and
  exits 1 on the first failure.
- `gama-l receipt verify` on a missing file now says so and exits 2 instead of raising.


## 2.10.0 — 2026-12-07

The five things a small program kept hitting, with the effects they declare:

- `read_file(path)` and `write_file(path, text)` with `fs.read` / `fs.write`. Paths are confined to
  `GAMA_L_FS_ROOT` (default: the working directory); an escape is refused by name.
- `date_add("2026-12-07", 30)` — ISO date arithmetic, no clock and no timezone surprises.
- `parse_currency("1.234,56")` and `parse_currency("1,234.56")` both return `1234.56`; the last
  separator wins.
- `http_json(url)` with `net.fetch`: https only, redirects refused, response capped at 1 MiB.
- The REPL (`gama-l repl`) and a formatter pass over the shipped examples; the LSP now reports the
  real version instead of `2.0-core`.


## 2.9.1 — 2026-12-07

- **`gama-l repl`**: an interactive session that keeps state across lines, accepts multi-line
  blocks, prints the value of a bare expression, and survives errors. `:help`, `:reset`,
  `:load FILE`, `:quit`. It is runtime-checked on purpose — a later line may use a name defined
  earlier, which the static checker cannot see.


## 2.9.0 — 2026-12-07

Model calls now carry a provenance level, and the bundle never reports more than it can prove:

- **`provider-signed`** — an Ed25519 attestation over `{model_id, prompt_sha256, response_sha256,
  nonce, issued_at}` verifies against the key in the record; `verify --provider-key` pins which key.
- **`replayed-from-weights`** — the record carries model id, weights hash, seed and sampler: a
  possibility to re-run, not evidence that anyone did.
- **`unattested`** — the default, stated plainly.
- `gama-l bundle verify --require-signed` fails unless every call is provider-signed, and
  `--provider-key` fails unless the signing key is the one you pinned.
- The runtime records a provider attestation when the endpoint returns one (Phala-style receipts,
  Tinfoil-style quotes are carried as opaque data), and `_entry` keeps those fields beside the four
  replay hashes.


## 2.8.0 — 2026-12-07

- **`gama-l bundle seal FILE --key SEED`** signs the manifest hash with Ed25519 (pure Python, the
  same arithmetic as the verifier); `verify --pubkey` pins the signer and a different key fails with
  `seal_wrong_key`. `--witness URL` additionally asks the public witness to countersign the same hash.
- **`gama-l bundle diff A B`** names the first divergence in the order a reviewer looks: source,
  receipts, calls, trace, stdout.
- **`GAMA_L_REQUIRE_GATE=1`** puts every direct tool call through the decision gate, not only the
  ones the model asks for; argument values are bound by name and passed to the gate. Off by default,
  so existing programs are unchanged.


## 2.7.0 — 2026-12-07

The thing the others do not have: a run that touched a model, provable offline.

- **`gama-l bundle build PROGRAM --out FILE`** writes one file binding the source (sha256), every
  model call (prompt and response hashes plus the response), the receipt chain and the stdout, with
  a manifest hash over all of it.
- **`gama-l bundle verify FILE`** checks it without running: manifest, source, every receipt and
  chain link, every recorded response, and that the trace belongs to the source hash.
- **`--rerun`** executes the program with `GAMA_L_ASK_MODE=replay`: calls are served from the
  bundle, no network and no model; stdout, receipts and trace must be identical or exit 1.
- Model calls now put `prompt_sha256`/`response_sha256` into the trace (both `ask` and `infer`).


## 2.6.2 — 2026-12-07

- Cold-machine measurement, not just a warm laptop: a bare `ubuntu:24.04` container reaches a
  verified receipt in **23.7 s** (14.8 s of that is `apt-get install python3-venv`). `docs/Dockerfile`
  reproduces exactly that machine, pinned to this release.


## 2.6.1 — 2026-12-07

- The README quick start is the measured path: virtualenv, `pip install gama-l`, `gama-l play`.
  Median of three runs with `--no-cache-dir`: 5.3 s + 1.8 s + 1.0 s = **8.1 s from nothing to a
  verified receipt**. `play` now prints its own elapsed time.


## 2.6.0 — 2026-12-07

- **`check --all-errors`**: one diagnostic per top-level statement instead of stopping at the
  first, so a repair loop sees every independent failure in one call. Declarations are checked
  first; a function body still fails fast, which is the granularity a repair works at.
- The VS Code extension declares its repository (it packages to a 19 KB `.vsix`; publication is a
  separate, deliberate step).
- A held-out 40-line task (`09_erp_posting`) is in the agent-written set: three line items, PDV 17%,
  a contract, a receipt. Both models passed zero-shot (claude first attempt, codex after one repair);
  the expected output is `NET 820.00 / PDV 139.40 / GROSS 959.40`.


## 2.5.0 — 2026-12-07

- **`gama-l serve`**: the compiler as a local HTTP service, for agents that are not Python.
  `POST /check` returns the same JSON diagnostics as the CLI, `POST /run` returns stdout, the
  receipts and the verifier's verdict, `GET /schema` returns the surface, and `/` is a small
  playground page. Binds 127.0.0.1 by default; `GAMA_L_SERVE_TOKEN` turns on bearer auth (the
  playground page stays public so a human can still open it).


## 2.4.0 — 2026-12-07

- **`E_CONTRACT`**: `check` now validates every `requires`/`ensures` clause without a solver — the
  clause must be `Bool`, every name must be a parameter, and `result` is only legal in `ensures`.
  It is a well-formedness check, not a proof, and the diagnostic carries line and column.
- **`x = 1`**: an assignment to an unbound name declares it in the current scope; a bound name is
  still an assignment. On a three-line program this is 13 tokens instead of 19 (lexer count in
  `tests/test_contracts_lean.py`).
- The formatter no longer drops `requires`/`ensures` (it used to rewrite a contract-bearing function
  without its contracts); a test now keeps `fmt` idempotent on them.


## 2.3.0 — 2026-12-07

- **Contracts on functions**: `requires` and `ensures` clauses, evaluated at call time with the
  parameters (and `result`) in scope. A violated clause stops the call and names the function.
  They are runtime contracts; the checker does not prove them.
- **Token-lean forms**: `x: Int = 1` declares without `let`, and `fn double(n: Int) -> Int = n * 2`
  is a whole function body. On a small program the pair is 19 tokens instead of 22 (measured with
  the lexer in `tests/test_contracts_lean.py`).
- `gama-l new --schema spec.json --full` emits a complete program — record, `infer`, `prove`,
  `verify` — and the result passes `check`.


## 2.2.0 — 2026-12-07

Making the language writable by an agent, not only by a person:

- `gama-l check FILE --json-errors` returns one JSON object with stable codes (`E_SYNTAX`,
  `E_TYPE`, `E_RUNTIME`) and the position, so an agent can fix what it broke without parsing prose.
- `gama-l schema [FILE]` prints the surface (keywords, builtins with effects, effect names, the
  agent forms) and, for a file, its records, enums and functions as JSON.
- `gama-l new --schema spec.json --out app.gm` turns a JSON schema into a record plus an `infer`
  skeleton; the generated file passes `check`.
- `AGENTS.md` (authoring guide, every snippet checked against the tree) and
  `skills/gama-l/SKILL.md` (same for a skill-aware client).
- `gama_mcp.py`: a stdio MCP server exposing `gama_check`, `gama_schema`, `gama_run`,
  `gama_version`, so an agent can call the compiler instead of shelling out.
- `gama_guard` no longer hardcodes a source path: it uses an installed `gama-decision`, or
  `GAMA_DECISION_PATH`, and refuses when neither is present.
- `--help` now lists the subcommands that were only reachable by name.


## 2.1.1 — 2026-12-07

- Documentation only. `REVIEW.md` still told a reviewer to install 2.0.23 and showed 2.0-era output,
  and the README quoted a test count from 2.0.13 (3476). Both now say what the current tree does:
  `gama-l==2.1.1`, 3561 tests, and the replay output includes `same_trace`.


## 2.1.0 — 2026-12-07

The agent layer, taken from the separate experiment and merged here after the tests moved with it.
Nothing in 2.0.23 changed behaviour; everything below is additive.

- `ask_json(prompt, schema)` and `infer Record "prompt"`: the answer must match a declared shape,
  is retried once, then refused with the field name. `infer` derives the schema from the record.
- `spawn` / `await`: bounded parallel calls (`GAMA_L_MAX_SPAWN`, default 8); children share the
  budget and the capability set.
- `budget N` / `calls_left()`: one counter for the run and every child; the call is refused before
  it leaves the machine.
- A deterministic trace: `trace_len()`, `trace_digest()`, `GAMA_L_TRACE_FILE`, and `replay` now
  compares the trace too. Events are ordered by the program, not by completion.
- `grant` / `revoke` / `capabilities()`: capability tokens, enforced with `GAMA_L_REQUIRE_CAPS=1`.
- `tool` declarations and `tools()`: a named capability boundary with a machine-readable schema.
- `agent("task", steps)`: the model picks a declared tool or answers; each turn spends budget.
- `guard`: every tool call passes `gama_decision`'s L0 gate first (allow/ask/deny, fail-closed).
  This is optional: without `gama-decision` installed, the guard refuses rather than bypasses.
- `GAMA_L_ROUTE`: a routing table for the model per task kind; `gama-l route` prints it.


## 2.0.23 — 2026-12-06

- **`gama-l ask "question"`** — one call to the configured OpenAI-compatible endpoint, printing the
  answer and the model/prompt hash. `GAMA_L_ASK_URL`, `GAMA_L_ASK_MODEL`, `GAMA_L_ASK_KEY`; http://
  is refused unless `GAMA_L_ASK_ALLOW_HTTP=1` for a local server.
- The transport reads the first complete JSON object instead of waiting for the connection to
  close, because some local servers (ollama among them) keep it open.


## 2.0.22 — 2026-12-06

- **`gama-l replay FILE.gm`** — runs the file twice into two fresh ledgers and prints
  `{"ok": true, "same_receipts": true, "same_output": true}` only when the hash sequence and the
  output are identical. The language has no clock and no randomness builtin, so a pure program is
  deterministic by construction; a program that reads a changing database is not, and this command
  says so by returning 1. Files the program appends to are not rolled back.


## 2.0.21 — 2026-12-06

- **`gama-l play`** — the 60-second demo: writes the shipped proof example to a temporary
  directory, runs it, then verifies the ledger in a **separate process**. Exits 0 only when both
  pass. No environment variables, no database, no network.
- **`gama-l --version`** prints the installed version (it used to be an argparse error).


## 2.0.20 — 2026-12-06

- **`gama-l receipt verify FILE`** — one command an auditor runs: every hash is recomputed, the
  `prev` chain is followed, `id` is checked, and each witness signature is verified. Exits 1 on any
  mismatch. Accepts our ledger (JSONL) and `gamai.receipt/1` envelopes.
- **`gama-l receipt countersign FILE`** — posts each digest to a witness (`https://gamai.io/witness`
  by default), stores the answer in `witnesses[]` outside the hash, and `verify` checks it. The
  Ed25519 check is a small pure-Python RFC 8032 implementation, tested against the RFC vector, so
  the verifier still has no dependencies.
- **`gama-l receipt wrap --kind mandate`** — turns a mandate receipt into a `gamai.receipt/1`
  envelope that keeps the mandate hash in `hashes.mandate`, so an approval and its execution travel
  as one artifact.
- `verify name` in a script also checks the witnesses attached to that receipt.


## 2.0.19 — 2026-12-06

- **A receipt can now be checked by a process that never ran the code that wrote it.** `verify name`
  resolves the proof from the ledger when the variable is not in scope, so an auditor's fresh
  `gama-l run check.gm` returns `ok:true` instead of `unknown variable`. Tested in
  `tests/test_cross_process_verify.py`.
- `run` exits 1 when any `verify` in the script reported `ok:false`. A failing check can no longer
  look like a successful run in CI.
- `verify` rejects a receipt whose `id` is not the first 16 hex characters of its hash
  (`id_mismatch`), because `id` was previously unauthenticated.


## 2.0.18 — 2026-12-06

- The first screen tells the truth: an interpreter (not a compiler), a core subset of `SPEC_2.0.md`,
  receipts as a hash chain plus optional HMAC (not public-key signatures), and `gama-os/` as an
  experiment rather than an operating system. The cross-sell table moved out of the opening.
- `gama-l test` from an installed wheel says the full suite ships with the source checkout and
  runs all 11 shipped examples instead of failing on a missing `tests/` directory.
- `gama-os/builder/gama-os.sh` accepts the documented `build <role>` form, detects the distribution
  instead of assuming Alpine, and stops with a clear message when `apk` or Firefox is missing
  rather than swallowing the error and printing DONE.


## 2.0.17 — 2026-12-06

- Release built and published by the tag workflow, so the files on PyPI carry a PEP 740 attestation
  naming this repository and commit. 2.0.16 was uploaded by token and has none, which made every
  downstream supply-chain check fail on it.


## 2.0.13 — 2026-12-01 (documentation)

- The README's test line said 3470/3470; `python3 -m unittest discover -s tests` runs **3476** and returns OK
  (measured today, 123.9 s). Documentation only.

## 2.0.12 — 2026-11-30

- **PyPI shipped a wheel only**, while the README says a PyPI-compatible sdist is built and published. The
  release workflow now builds the PEP 517 sdist from `v2/` and uploads it next to the deterministic wheel, so
  the source can be downloaded from the package page.
- No language change.

## 2.0.11 — 2026-11-29

**No new language features; the package now does what its README says.**

- **The examples ship with the wheel** (`gama_l_examples/*.gm`) and `gama-l examples --out DIR` writes them
  out, so the README's first command works on a fresh `pip install`. Before, `gama-l run examples/hello.gm`
  could not work from PyPI and `gama-l doctor` reported FAIL (5/8); it is 8/8 from an installed wheel now.
- `gama_doctor` looks for the packaged examples first, so a wheel install needs no source tree.
- **Claims corrected:** the README called the hash chain "proofs" and the kiosk installer an "OS product
  line". `prove`/`verify` is SHA-256 + `prev` link + optional HMAC — integrity, not a public-key signature —
  and `gama-os/` is an experiment with its own README saying so.

## 2.0.10 — 2026-11-29

- **The published wheel is now verifiable.** `[build-system]` pins `setuptools==78.1.0` and the release
  workflow installs exactly that version before building, so the wheel `release.py` produces on a runner
  is the wheel a reader can produce locally. A new step after publishing rebuilds the tag and compares
  SHA-256 with PyPI; a single differing byte fails the release.
- No language or runtime change.

## 2.0.9 — 2026-11-29

- Documentation only: the packaged README carries the shared stack block.