# GAMAB-1 — reviewer bundle format

A `.gamab` is one zip file a reviewer can be sent and can check offline. This document is the format
and `spec/verify_gamab.py` is a second, independent verifier (standard library only).

## Members

| file | required | content |
|---|---|---|
| `close.json` | yes | one closing record, `scheme: "gama-l.close/1"` |
| `receipts.jsonl` | yes | the receipts the closing sums, one JSON object per line, in order |
| `manifest.json` | yes | `{scheme, close_id, head, count, signed, files: {name: {sha256, bytes}}}` |
| `witness.json` | no | a stored witness answer (`head`, `count`, `at`, signature) |
| `documents.jsonl` | no | a fiscal document chain |
| `README.txt` | no | what the file is, in plain words |

Any other member is refused (`unexpected_file`). Nothing is executed; no network is used.

## Checks a verifier must perform

1. **manifest** — for every member named in `manifest.files`, `sha256(bytes)` equals the stated value.
2. **receipt hash** — `sha256(prev + canonical({name,value}))` equals the record's own `sha256`, where
   `canonical` is `gama-l.jcs1` (below) and `prev` is `record.prev` or `GENESIS`.
3. **chain** — each record's `prev` equals the previous record's `sha256`; the first is `GENESIS`.
4. **closing head and count** — `close.head` equals the last receipt's `sha256`; `close.count` equals
   the number of lines.
5. **close id** — `sha256("gama-l.close/1\n" + canonical(body))` equals `close.close_id`, where `body`
   is the closing without `close_id`, `sig`, `sig_alg`, `public_key`, `key_id`.
6. **signature** (optional but expected) — `Ed25519.verify(sig, bytes.fromhex(close_id))` with the key
   in `close.public_key`; if a key is pinned by the caller, it must match (`wrong_signer`).

## `gama-l.jcs1`

UTF-8. Object keys sorted by UTF-16 code unit order, `:` and `,` with no spaces, strings escaped as
JSON requires but non-ASCII left unescaped, `-0` written as `0`, `NaN`/`Infinity` refused, integers
without a decimal point. The scheme name is part of every digest, so a document digest cannot be
reused as a key thumbprint.

## What a verified bundle does and does not prove

Proves: these files are the ones the manifest names; every receipt hashes to its own value; the chain
links; the closing totals the receipts; the closing has not been edited since it was signed.

Does not prove: that the amounts are correct, that every receipt that should exist does, or that the
issuer's key belongs to the party you think it does unless you pinned it.

## Reference verifier

```bash
python3 spec/verify_gamab.py review.gamab [--pubkey issuer.pub]
# exit 0 verified · 1 a named check failed · 2 not a bundle
```

It shares the format, not the code: `tests/test_gamab_spec.py` builds a bundle with `gama_pack` and
requires this verifier to accept it, so the two implementations cannot drift apart silently.
