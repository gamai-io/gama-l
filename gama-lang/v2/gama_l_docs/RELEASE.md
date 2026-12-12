# Release rules

One rule, and it exists because we broke it: **publish through the tag, never with `twine` from a
machine.**

## Why

PyPI attaches a **PEP 740 provenance attestation** only when the upload comes from a trusted publisher
(GitHub Actions with OIDC). A wheel uploaded with a token has no attestation, and `pypi.org/integrity/...`
answers `404` forever — the file is immutable. The code can be identical and the evidence is not.

Versions 3.33.1 through 3.34.1 are in that state. 3.34.2 is the first one published by the workflow again.

## How a release happens

```bash
# 1. the version in pyproject.toml and the tag must match — the workflow fails if they do not
grep '^version' gama-lang/v2/pyproject.toml
python3 -m unittest discover -s gama-lang/v2/tests        # must be green locally first

# 2. commit, tag, push (the tag is what publishes)
git add -A && git commit -m "X.Y.Z: …"
git tag vX.Y.Z
git push origin main && git push origin refs/tags/vX.Y.Z
```

`.github/workflows/release.yml` runs `build` → `publish` (`pypa/gh-action-pypi-publish`). The publish job
is the only thing allowed to talk to PyPI.

## Check the result (do not trust the green check)

```bash
curl -s https://pypi.org/pypi/gama-l/json | python3 -c "import sys,json;print(json.load(sys.stdin)['info']['version'])"
curl -s -o /dev/null -w '%{http_code}\n' \
  "https://pypi.org/integrity/gama-l/X.Y.Z/gama_l-X.Y.Z-py3-none-any.whl/provenance"   # want 200
```

`404` means the upload did not come from CI. Do not "fix" it by uploading again — the version is taken.

## When things go wrong

| symptom | what it means | what to do |
|---|---|---|
| publish job: `File already exists` | the version was uploaded by someone/something else | bump the patch version and tag again; never delete/reuse |
| `build` fails the tag check | tag and `pyproject.toml` disagree | delete the tag, fix the version, re-tag |
| provenance `404` after a green run | the file came from a token upload, not this run | leave it; note it in CHANGELOG; ship the next patch |
| CI `startup_failure` | repository-level Actions problem, not the code | check `gh api repos/<org>/<repo>/actions/runs`; retry later |

## The other packages

`gama-decision-os`, `gama-mandate`, `proofgate-runtime`, `sigil-profile` and `gama-agent` are published
the same way and all carry provenance. If one of them shows `404`, it was published by hand — same rule
applies.
