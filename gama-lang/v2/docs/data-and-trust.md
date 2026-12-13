# Data and trust — what this repository actually does

A file-and-function inventory, in the shape We Lock AI uses for Lumos: every claim names the code that
performs it and the test that holds it. A control that is not in this table is not part of the guarantee.

Status: written 2026-12-12 against the tree at `3.33.3`. The test `tests/test_data_and_trust.py` fails if
a file named here disappears or a test named here is deleted — so this page cannot rot quietly.

## Applied controls

| Control | Where | What it does | Enforced? | Test |
|---|---|---|---|---|
| Receipt hash chain | `gamal2.py` `_proof_payload` | each record hashes `prev + canonical(name,value)`; a changed record breaks every hash after it | always | `tests/test_v2.py` |
| Ed25519 receipts | `gama_receipt.py` `ed25519_sign` / `ed25519_verify` | every `prove` is signed when `GAMA_L_PROOF_KEY_FILE` (or `GAMA_L_PROOF_SIGN=1`) is set | only with a key — unsigned ledgers still verify as tamper-evident | `tests/test_signed_receipts.py` |
| Second signature (four eyes) | `gama_receipt.py` `cosign_file` | approver signs the *recomputed* hash; `verify --require-signers N` refuses fewer distinct keys | on request | `tests/test_dual_control.py` |
| Signer pinning | `gamal2.py` receipt verify (`GAMA_L_PROOF_PUBKEY`) | a valid signature by another key is `wrong_signer`, not success | on request | `tests/test_signed_receipts.py` |
| Append atomicity | `gamal2.py` ledger append (`flock`) | tail-read, hash and append happen under one exclusive lock | when `fcntl` exists | `tests/test_ledger_audit.py` |
| Anchor / truncation check | `gama_receipt.audit_file` | `receipt anchor` writes `{head,count}`; audit reports `head_changed` / `truncated` | on request | `tests/test_ledger_audit.py` |
| Canonical form | `gama_canon.py` (`gama-l.jcs1`) | sorted keys, no whitespace, `-0` as `0`, NaN refused; scheme name inside the digest | always for new formats | `tests/test_canon.py` |
| Named rounding | `gama_money.py` `minor_units` / `quantize` | ISO 4217 minor units; `half_even` default, `half_up` on request; unknown currency refused | always | `tests/test_money.py` |
| Gate before effect | `gamal2.py` `_allowance_receipt` + `gama_guard.require` | an allowed tool call writes `allowed_<tool>_*` with the decision; a denial writes `refused_<tool>_*` and nothing runs | when `GAMA_L_REQUIRE_GATE=1`; agent loops always | `tests/test_allowance_receipt.py` |
| No silent approval bypass | `gama_guard.py` (`GAMA_L_ASSUME_APPROVED`) | proceeding under an assumption records `approver: "unrecorded"`, `assumed: true` | always recorded | `tests/test_allowance_receipt.py` |
| Delegation enforced before the run | `gamal2.py` `_delegation_guard` | unsigned / expired / revoked delegation stops execution with `delegation_*` and writes zero receipts | when `GAMA_L_DELEGATION` is set | `tests/test_delegation_runtime.py` |
| Closing arithmetic refusals | `gama_close.py` `period_range` / `_amount_of` | floats, missing amounts, mixed currencies, extra decimals and non-contiguous periods are refused, not summed | always | `tests/test_close.py` |
| Period lock | `gama_journal.py` `lock_period` / `assert_open` | after a month is closed, an entry dated inside it is `period_locked` and the journal is untouched | always | `tests/test_journal.py` |
| Reviewer package | `gama_pack.py` `write_bundle` / `verify_bundle` | zip of close + receipts + manifest; a changed byte is `file_changed`; unexpected members refused | always | `tests/test_pack.py` |
| Browser verification | `docs/verify.html` | manifest digests, every receipt hash, chain, `close_id`, totals and Ed25519 via WebCrypto, offline | always (static page) | `tests/test_verify_html.py` |
| Bitcoin time anchor | `gama_timestamp.py` `ots_stamp` / `ots_status` | the ledger head is stamped into the public OpenTimestamps calendars; pending is reported as pending, never as confirmed | on request | `tests/test_ots.py` |
| External time anchor | `gama_timestamp.py` `stamp` / `verify` | an RFC 3161 TSA signs the ledger head; the reply is stored and checked offline | on request | `tests/test_timestamp.py` |
| Server refuses to sign | `gama_serve.py` `_ledger_op` | `/close`, `/audit`, `/pack`, `/merge` never take a key; signing stays on the CLI | always | `tests/test_serve.py` |
| Witness publish is dry by default | `gama_witness.py` `publish` | prints exactly what would leave the machine; sends only with `--yes` | always | `tests/test_witness.py` |
| SM2/SM3 verification | `gama_sm2.py` | verifies SM2 over SM3 against OpenSSL-made vectors; verification only, no signing | on request | `tests/test_sm2.py` |
| GOST 34.10-2012 verification | `gama_gost.py` `verify_e` | RFC 7091 example reproduced number by number (RFC test parameters, not `id-tc26`) | on request | `tests/test_gost.py` |
| Network is opt-in and https | `gamal2.py` `http_json` | plain http only with `GAMA_L_ALLOW_HTTP=1` | always | `tests/test_v2.py` |
| Filesystem confinement | `gamal2.py` `_fs_path` | reads/writes must resolve inside `GAMA_L_FS_ROOT` | always | `tests/test_v2.py` |
| No third-party dependencies | `pyproject.toml` | the wheel imports only the standard library; `gama-decision`/`mcp` are optional and refused when absent | always | `tests/test_packaging.py` |

## Known limits (not controls)

| Limit | What it means |
|---|---|
| A receipt proves bytes, not arithmetic | changing `117.00` to `999.00` breaks the chain; a wrong rate that was always `117.00` does not |
| A chain cannot see its own tail | a shortened ledger is a valid shorter chain — that is what `receipt anchor` and `--witness` are for |
| `provider-signed` is a claim about a key | it says a key signed the record, not that a specific vendor produced it; pin the key if identity matters |
| GOST is RFC test parameters | `gost-2012-256` implements the RFC 7091 example curve, not the `id-tc26` production sets |
| Gate availability | with `GAMA_L_REQUIRE_GATE=1` and no `gama-decision`, the run fails closed; with `GAMA_L_WRAP_GATE=0` it proceeds and the receipt says `gate disabled` |
| No outside users yet | 0 stars, 0 forks; the PyPI download count is mostly our own CI. Nothing here is independently audited |

## How to check this page itself

```bash
python3 -m unittest tests.test_data_and_trust -v     # every file and test named above still exists
gama-l receipt verify LEDGER --require-signature     # the mechanism, on real data
```
