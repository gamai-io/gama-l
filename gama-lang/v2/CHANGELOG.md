# Changelog

## 2.0.10 — 2026-11-29

- **The published wheel is now verifiable.** `[build-system]` pins `setuptools==78.1.0` and the release
  workflow installs exactly that version before building, so the wheel `release.py` produces on a runner
  is the wheel a reader can produce locally. A new step after publishing rebuilds the tag and compares
  SHA-256 with PyPI; a single differing byte fails the release.
- No language or runtime change.

## 2.0.9 — 2026-11-29

- Documentation only: the packaged README carries the shared stack block.
