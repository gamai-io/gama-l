# gama-os — an experiment, not a product

This directory contains a **93-line shell installer** that turns a Linux box into a locked-down kiosk
pointing at a URL, plus a small launcher page and a roadmap document. It is kept in the repository for
reference.

It is **not** an operating system, **not** a distribution, and **not** part of the `gama-l` product. Earlier
documentation called it an "OS product line"; that claim was wrong and has been removed (portfolio audit,
2026-11-29). If a kiosk installer is ever wanted as a product, it needs its own repository, tests and
support story.

Nothing here is required to install or use `gama-l`:

```bash
pip install gama-l
gama-l examples --out examples && gama-l run examples/hello.gm
```
