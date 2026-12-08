"""A closing package: everything a reviewer needs, in one directory, checked by one command.

The point of a package is that it survives being moved. Someone copies it to a laptop, opens it a
month later, and asks two questions: are these the files you said they were, and does the arithmetic
still come out? Both are answerable offline:

    close.json        the signed closing record (`gama-l.close/1`)
    receipts.jsonl    exactly the receipts that closing sums, in order
    witness.json      optional: a dated mark kept by someone else
    manifest.json     sha256 and size of every file above, plus the close_id

`verify_pack` recomputes the closing from `receipts.jsonl` alone, compares it with `close.json`,
checks every file against the manifest, and — with a public key — checks the signature. A file added
to the directory changes nothing; a file changed in it is named.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import pathlib

import gama_close
import gama_receipt as R

SCHEME = "gama-l.pack/1"
FILES = ("close.json", "receipts.jsonl", "manifest.json", "witness.json")


class PackError(ValueError):
    pass


def _digest(path: pathlib.Path) -> tuple[str, int]:
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest(), len(data)


def build(ledger_path: str, out_dir: str, seed: bytes | None = None,
          start: int | None = None, end: int | None = None,
          witness: dict | None = None, previous: dict | None = None) -> dict:
    """Write the package. `seed` signs the closing; without it the package is unsigned and says so."""
    out = pathlib.Path(out_dir)
    records = R.load_records(ledger_path)
    closing = gama_close.build(ledger_path, start, end, previous)
    if seed is not None:
        closing = gama_close.sign(closing, seed)
    window = records[int(closing["from_index"]) - 1:int(closing["to_index"])]
    out.mkdir(parents=True, exist_ok=True)
    (out / "close.json").write_text(json.dumps(closing, ensure_ascii=False, indent=1) + "\n",
                                    encoding="utf-8")
    with open(out / "receipts.jsonl", "w", encoding="utf-8") as fh:
        for record in window:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    if witness:
        (out / "witness.json").write_text(json.dumps(witness, ensure_ascii=False, indent=1) + "\n",
                                          encoding="utf-8")
    manifest = {"scheme": SCHEME, "close_id": closing["close_id"],
                "head": closing["head"], "count": closing["count"],
                "signed": closing.get("sig_alg") == "ed25519",
                "files": {}}
    for name in ("close.json", "receipts.jsonl", "witness.json"):
        path = out / name
        if path.exists():
            digest, size = _digest(path)
            manifest["files"][name] = {"sha256": digest, "bytes": size}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n",
                                       encoding="utf-8")
    return manifest


def verify(pack_dir: str, public_key: bytes | None = None) -> dict:
    """Check the files against the manifest, then the arithmetic against the receipts."""
    root = pathlib.Path(pack_dir)
    problems = []
    try:
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        closing = json.loads((root / "close.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"ok": False, "problems": ["unreadable_package: %s" % exc]}
    files = manifest.get("files") or {}
    for name, stated in files.items():
        path = root / name
        if not path.exists():
            problems.append("missing_file: %s" % name)
            continue
        digest, size = _digest(path)
        if digest != stated.get("sha256"):
            problems.append("file_changed: %s" % name)
        if size != stated.get("bytes"):
            problems.append("file_size_changed: %s" % name)
    if closing.get("close_id") != manifest.get("close_id"):
        problems.append("manifest_close_id_mismatch")
    recomputed = None
    try:
        recomputed = gama_close.build(str(root / "receipts.jsonl"),
                                      closing.get("from_index"), closing.get("to_index"))
    except gama_close.CloseError as exc:
        problems.append(exc.code)
    if recomputed:
        for field in ("head", "count", "records_digest", "accounts_digest", "total", "first_prev"):
            if str(recomputed.get(field)) != str(closing.get(field)):
                problems.append("%s_mismatch" % field)
        # `close_id` is not compared here: it covers the timestamp of the original closing, which a
        # recomputation must not pretend to reproduce. The fields above are the arithmetic.
    verdict = gama_close.verify(closing, None, public_key)
    if not verdict["ok"]:
        problems.extend(verdict["problems"])
    witness_result = None
    if (root / "witness.json").exists():
        import gama_witness
        try:
            witness = json.loads((root / "witness.json").read_text(encoding="utf-8"))
            witness_result = gama_witness.check(witness, str(root / "receipts.jsonl"))
            if not witness_result["ok"]:
                problems.extend("witness_%s" % item for item in witness_result["problems"])
        except (OSError, ValueError) as exc:
            problems.append("witness_unreadable: %s" % exc)
    return {"ok": not problems, "problems": problems, "close_id": closing.get("close_id"),
            "count": closing.get("count"), "total": closing.get("total"),
            "files": len(files), "signed": closing.get("sig_alg") == "ed25519",
            "witness": bool(witness_result), "recomputed": recomputed is not None}


# --------------------------------------------------------------------------- one file
BUNDLE_SUFFIX = ".gamab"
BUNDLE_FILES = ("close.json", "receipts.jsonl", "manifest.json", "witness.json",
                "documents.jsonl", "README.txt")

README_TEXT = """GAMA-L review bundle ({scheme})

What this is: a closing record, the receipts it sums, and a manifest of their sha256.
What to do: run `gama-l receipt verify-bundle <this file>` (pip install gama-l).
            With the issuer's public key: add --pubkey issuer.pub, --require-signature.

What it proves: these receipts existed, were not altered, and add up to the stated totals.
What it does not prove: that every receipt that should exist does, or that the money was really
spent. A closing is arithmetic over what was written, not an audit opinion.
"""


def write_bundle(ledger_path: str, out_path: str, seed: bytes | None = None,
                 start: int | None = None, end: int | None = None, period: str | None = None,
                 witness: dict | None = None, documents: str | None = None) -> dict:
    """Write one `.gamab` file: a zip of the package, with a fixed timestamp so it is reproducible."""
    import tempfile
    import zipfile
    with tempfile.TemporaryDirectory() as tmp:
        closing = gama_close.build(ledger_path, start, end, None, period)
        if seed is not None:
            closing = gama_close.sign(closing, seed)
        records = R.load_records(ledger_path)
        window = records[int(closing["from_index"]) - 1:int(closing["to_index"])]
        root = pathlib.Path(tmp)
        (root / "close.json").write_text(json.dumps(closing, ensure_ascii=False, indent=1) + "\n",
                                         encoding="utf-8")
        with open(root / "receipts.jsonl", "w", encoding="utf-8") as fh:
            for record in window:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        if witness:
            (root / "witness.json").write_text(json.dumps(witness, ensure_ascii=False, indent=1) + "\n",
                                               encoding="utf-8")
        if documents:
            pathlib.Path(root / "documents.jsonl").write_bytes(pathlib.Path(documents).read_bytes())
        (root / "README.txt").write_text(README_TEXT.format(scheme=SCHEME), encoding="utf-8")
        manifest = {"scheme": SCHEME, "close_id": closing["close_id"], "head": closing["head"],
                    "count": closing["count"], "signed": closing.get("sig_alg") == "ed25519",
                    "files": {}}
        for name in BUNDLE_FILES:
            path = root / name
            if path.exists() and name != "manifest.json":
                digest, size = _digest(path)
                manifest["files"][name] = {"sha256": digest, "bytes": size}
        (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n",
                                            encoding="utf-8")
        out = pathlib.Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name in BUNDLE_FILES:
                path = root / name
                if not path.exists():
                    continue
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o600 << 16
                archive.writestr(info, path.read_bytes())
        return dict(manifest, file=str(out), bytes=out.stat().st_size)


def verify_bundle(path: str, public_key: bytes | None = None) -> dict:
    """Check a `.gamab` without the ledger it came from: unpack into a temp dir and verify."""
    import tempfile
    import zipfile
    archive_path = pathlib.Path(path)
    problems = []
    try:
        archive = zipfile.ZipFile(archive_path)
    except (OSError, zipfile.BadZipFile) as exc:
        return {"ok": False, "problems": ["not_a_bundle: %s" % exc]}
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        for info in archive.infolist():
            if info.filename not in BUNDLE_FILES:
                problems.append("unexpected_file: %s" % info.filename)
                continue
            if info.file_size > 64 * 1024 * 1024:
                problems.append("file_too_large: %s" % info.filename)
                continue
            (root / info.filename).write_bytes(archive.read(info))
        result = verify(str(root), public_key)
        result["problems"] = problems + result["problems"]
        result["ok"] = not result["problems"]
        result["bundle"] = str(archive_path)
        result["bytes"] = archive_path.stat().st_size
        return result
