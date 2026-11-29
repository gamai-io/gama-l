# Changelog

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