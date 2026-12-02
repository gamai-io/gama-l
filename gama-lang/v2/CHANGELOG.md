# Changelog

## 2.0.14 — 2026-12-03

- Metadata only: PyPI project links now include the writing (dev.to), X and the site.
  No code change; numbers identical to 2.0.13. Published through the API-token workflow, so this
  version carries no PEP 740 attestation; 2.0.13 remains the attested build.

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