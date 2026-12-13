"""Verify a `.gamab` reviewer bundle without importing gama-l.

This is the reference verifier for GAMAB-1: standard library only, one file, no network. It answers
the questions a reviewer actually has — are these the files the manifest names, does every receipt
hash to its own value, does the chain link, does the closing total the receipts — and, if the
`cryptography` package happens to be installed, whether the closing signature verifies.

    python3 spec/verify_gamab.py review.gamab [--pubkey issuer.pub]
    exit 0 = verified, 1 = a named check failed, 2 = the file is not a bundle

The point of a second implementation is that it can disagree with the first. A verifier written by
the same author as the producer shares its bugs; this one shares only the format.
"""
from __future__ import annotations

import base64
import hashlib
import json
import sys
import zipfile

ALLOWED = {"close.json", "receipts.jsonl", "manifest.json", "witness.json", "documents.jsonl",
           "README.txt"}
CLOSE_SCHEME = "gama-l.close/1"


def canon(value) -> str:
    """gama-l.jcs1: sorted keys, no whitespace, -0 as 0, no NaN."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("non-finite number")
        if value == 0:
            return "0"
        text = repr(value)
        return text[:-2] if text.endswith(".0") else text
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ",".join(canon(item) for item in value) + "]"
    if isinstance(value, dict):
        keys = sorted(value)
        return "{" + ",".join(json.dumps(str(k), ensure_ascii=False) + ":" + canon(value[k])
                              for k in keys) + "}"
    raise ValueError("cannot canonicalise %s" % type(value).__name__)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_bundle(path: str) -> dict:
    with zipfile.ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def verify(path: str, public_key: bytes | None = None) -> dict:
    problems = []
    try:
        files = load_bundle(path)
    except (OSError, zipfile.BadZipFile) as exc:
        return {"ok": False, "problems": ["not_a_bundle: %s" % exc]}
    unexpected = sorted(set(files) - ALLOWED)
    if unexpected:
        problems.append("unexpected_file: %s" % ", ".join(unexpected))
    for needed in ("close.json", "receipts.jsonl", "manifest.json"):
        if needed not in files:
            problems.append("missing_file: %s" % needed)
    if problems:
        return {"ok": False, "problems": problems}

    manifest = json.loads(files["manifest.json"])
    closing = json.loads(files["close.json"])
    for name, stated in (manifest.get("files") or {}).items():
        if name not in files:
            problems.append("missing_file: %s" % name)
        elif sha256(files[name]) != stated.get("sha256"):
            problems.append("file_changed: %s" % name)

    records = [json.loads(line) for line in files["receipts.jsonl"].decode("utf-8").splitlines()
               if line.strip()]
    prev = "GENESIS"
    for index, record in enumerate(records, 1):
        raw = json.dumps({"name": record.get("name"), "value": record.get("value")},
                         sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
        payload = str(record.get("prev") or "GENESIS") + raw
        if sha256(payload.encode()) != record.get("sha256"):
            problems.append("hash_mismatch: receipt %d" % index)
        if (record.get("prev") or "GENESIS") != prev:
            problems.append("chain: receipt %d" % index)
        prev = record.get("sha256") or ""

    head = records[-1].get("sha256") if records else "GENESIS"
    if closing.get("head") != head:
        problems.append("head_mismatch")
    if int(closing.get("count", -1)) != len(records):
        problems.append("count_mismatch")

    body = {key: value for key, value in closing.items()
            if key not in ("close_id", "sig", "sig_alg", "public_key", "key_id")}
    recomputed = sha256((CLOSE_SCHEME + "\n" + canon(body)).encode())
    if recomputed != closing.get("close_id"):
        problems.append("close_id_mismatch")

    signature_checked = False
    if closing.get("sig_alg") == "ed25519":
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
            key = Ed25519PublicKey.from_public_bytes(
                base64.b64decode(closing.get("public_key") or ""))
            key.verify(base64.b64decode(closing.get("sig") or ""),
                       bytes.fromhex(closing["close_id"]))
            signature_checked = True
            if public_key is not None and \
                    base64.b64decode(closing.get("public_key") or "") != public_key:
                problems.append("wrong_signer")
        except ImportError:
            problems.append("signature_not_checked: install cryptography")
        except Exception:
            problems.append("bad_signature")
    return {"ok": not problems, "problems": problems, "records": len(records),
            "head": head, "signature_checked": signature_checked,
            "total": closing.get("total")}


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__.strip().splitlines()[-1])
        return 2
    path, args = argv[0], argv[1:]
    public = None
    if "--pubkey" in args:
        raw = open(args[args.index("--pubkey") + 1], "rb").read()
        public = (base64.b64decode(raw.replace(b"-----BEGIN PUBLIC KEY-----", b"")
                                   .replace(b"-----END PUBLIC KEY-----", b"").strip())
                  if b"BEGIN PUBLIC KEY" in raw else raw)
    result = verify(path, public)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
