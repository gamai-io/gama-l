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
