"""Offline receipt operations for GAMA-L: verify, countersign, wrap.

A record is one JSON object per line (JSONL) with the fields the interpreter writes:

    {"name", "value", "sha256", "prev", "id", "ts", "intent"?, "lease"?, "sig"?}

`sha256 = SHA256(prev + canonical(raw) + intent + lease)` where raw is the proof payload of
`name` and `value` (see `_proof_raw`/`_proof_payload` in gamal2). Witnesses are stored next to
the record, never inside the hash, so a countersignature cannot change what was signed.

Nothing here needs the network except `countersign`, which posts a digest.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import tempfile
import urllib.error
import urllib.request
from decimal import Decimal

DEFAULT_WITNESS = os.environ.get("GAMA_L_WITNESS", "https://gamai.io/witness")


# --------------------------------------------------------------------------- hashing

def _canon(value) -> str:
    """Pinned historical canonical form for the receipt envelope — do not change it.

    Every receipt written since 2.x hashes through this function, so any edit changes the digest of
    ledgers that already exist. New formats (`gama_fiscal`, `gama_authority`) use `gama_canon`
    instead; this one stays as it is, with `Decimal` rendered as a string.
    """
    if isinstance(value, dict):
        return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + _canon(value[k])
                              for k in sorted(value)) + "}"
    if isinstance(value, list):
        return "[" + ",".join(_canon(v) for v in value) + "]"
    if isinstance(value, Decimal):
        return json.dumps(format(value, "f"))
    return json.dumps(value, ensure_ascii=False, default=str)


def proof_raw(name, value) -> str:
    """Delegate to the interpreter so the two can never drift apart."""
    import gamal2
    return gamal2._proof_raw(name, value)


def proof_payload(prev, raw: str, intent, lease) -> str:
    import gamal2
    return gamal2._proof_payload(prev, raw, intent, lease)


def record_hash(rec: dict) -> str:
    import gamal2
    raw = gamal2._proof_raw(rec.get("name"), rec.get("value"))
    payload = gamal2._proof_payload(rec.get("prev") or "GENESIS", raw,
                                    rec.get("intent"), rec.get("lease"), rec.get("seq"))
    return hashlib.sha256(payload.encode()).hexdigest()


# --------------------------------------------------------------------------- Ed25519 (RFC 8032)

_Q = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _Q - 2, _Q)) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)


def _inv(x: int) -> int:
    return pow(x, _Q - 2, _Q)


def _recover_x(y: int, sign: int) -> int:
    x2 = (y * y - 1) * _inv(_D * y * y + 1) % _Q
    x = pow(x2, (_Q + 3) // 8, _Q)
    if (x * x - x2) % _Q:
        x = x * _I % _Q
    if (x * x - x2) % _Q:
        raise ValueError("not a point")
    if (x & 1) != sign:
        x = _Q - x
    return x


_BY = 4 * _inv(5) % _Q
_BX = _recover_x(_BY, 0)
_B = (_BX, _BY, 1, _BX * _BY % _Q)          # x, y, z, t (extended coordinates)


def _add(P, Q):
    x1, y1, z1, t1 = P
    x2, y2, z2, t2 = Q
    a = (y1 - x1) * (y2 - x2) % _Q
    b = (y1 + x1) * (y2 + x2) % _Q
    c = 2 * t1 * t2 * _D % _Q
    d = 2 * z1 * z2 % _Q
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % _Q, g * h % _Q, f * g % _Q, e * h % _Q)


def _mul(s: int, P):
    R = (0, 1, 1, 0)
    while s:
        if s & 1:
            R = _add(R, P)
        P = _add(P, P)
        s >>= 1
    return R


def _decode_point(b: bytes):
    if len(b) != 32:
        raise ValueError("point must be 32 bytes")
    y = int.from_bytes(b, "little") & ((1 << 255) - 1)
    sign = b[31] >> 7
    x = _recover_x(y, sign)
    return (x, y, 1, x * y % _Q)


def _encode_point(P) -> bytes:
    x, y, z, _t = P
    zi = _inv(z)
    x, y = x * zi % _Q, y * zi % _Q
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def ed25519_verify(public_key: bytes, signature: bytes, message: bytes) -> bool:
    """True when `signature` is a valid Ed25519 signature of `message` under `public_key`."""
    try:
        if len(signature) != 64 or len(public_key) != 32:
            return False
        A = _decode_point(public_key)
        R = _decode_point(signature[:32])
        S = int.from_bytes(signature[32:], "little")
        if S >= _L:
            return False
        h = int.from_bytes(hashlib.sha512(signature[:32] + public_key + message).digest(), "little") % _L
        left = _mul(S, _B)
        right = _add(R, _mul(h, A))
        return _encode_point(left) == _encode_point(right)
    except Exception:
        return False


def ed25519_public_key(seed: bytes) -> bytes:
    if len(seed) != 32:
        raise ValueError("an Ed25519 seed is 32 bytes")
    h = hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return _encode_point(_mul(a, _B))


def ed25519_sign(seed: bytes, message: bytes) -> bytes:
    """RFC 8032 signing, the same arithmetic the verifier uses (no dependencies)."""
    if len(seed) != 32:
        raise ValueError("an Ed25519 seed is 32 bytes")
    h = hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    prefix = h[32:]
    public = _encode_point(_mul(a, _B))
    r = int.from_bytes(hashlib.sha512(prefix + message).digest(), "little") % _L
    R = _encode_point(_mul(r, _B))
    k = int.from_bytes(hashlib.sha512(R + public + message).digest(), "little") % _L
    S = (r + k * a) % _L
    return R + int.to_bytes(S, 32, "little")


def check_witnesses(rec: dict, digest: str) -> list:
    """Return a list of problems with the witnesses attached to `rec` (empty when fine)."""
    problems = []
    for i, w in enumerate(rec.get("witnesses") or [], 1):
        if not isinstance(w, dict):
            problems.append("witness_%d:not_an_object" % i)
            continue
        alg = (w.get("alg") or "").lower()
        try:
            pub = base64.b64decode(w.get("public_key") or "")
            sig = base64.b64decode(w.get("sig") or "")
        except Exception:
            problems.append("witness_%d:bad_base64" % i)
            continue
        if alg.startswith("ed25519"):
            if not ed25519_verify(pub, sig, digest.encode("utf-8")):
                problems.append("witness_%d:bad_signature" % i)
        else:
            problems.append("witness_%d:unverified_alg(%s)" % (i, alg or "?"))
    return problems


# --------------------------------------------------------------------------- files

def load_records(path: str) -> list:
    with open(path, encoding="utf-8") as fh:
        text = fh.read().strip()
    if not text:
        return []
    if text.lstrip().startswith("["):
        data = json.loads(text)
        return data if isinstance(data, list) else [data]
    if text.lstrip().startswith("{"):
        # either one object or JSONL
        try:
            return [json.loads(text)]
        except json.JSONDecodeError:
            pass
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _write_records(path: str, records: list) -> None:
    directory = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".receipts.")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
    os.replace(tmp, path)


# --------------------------------------------------------------------------- operations

def envelope_hash(env: dict) -> str:
    """Hash rule of gamai.receipt/1: everything except receipt_hash, sig and witnesses."""
    body = {k: v for k, v in env.items() if k not in ("receipt_hash", "sig", "witnesses")}
    return hashlib.sha256(_canon(body).encode()).hexdigest()


def _verify_envelopes(records: list) -> dict:
    bad = []
    for index, env in enumerate(records, 1):
        errs = []
        digest = envelope_hash(env)
        if digest != str(env.get("receipt_hash", "")):
            errs.append("hash_mismatch")
        errs.extend(check_witnesses(env, digest))
        if errs:
            bad.append({"index": index, "name": env.get("subject", {}).get("kind"), "errors": errs})
    return {"ok": not bad, "records": len(records), "bad": bad, "warnings": [],
            "kind": "gamai.receipt/1"}


def verify_file(path: str, require_signature: bool = False,
                require_signers: int = 0) -> dict:
    records = load_records(path)
    if records and any(isinstance(r, dict) and r.get("schema") == "gamai.receipt/1" for r in records):
        return _verify_envelopes(records)
    prev = "GENESIS"
    bad = []
    warnings = []
    for index, rec in enumerate(records, 1):
        errs = []
        digest = record_hash(rec)
        if digest != str(rec.get("sha256", "")):
            errs.append("hash_mismatch")
        if rec.get("prev") != prev:
            errs.append("chain")
        rid = rec.get("id")
        if isinstance(rid, str) and rid and not digest.startswith(rid):
            errs.append("id_mismatch")
        if require_signature and not rec.get("sig"):
            errs.append("missing_signature")
        if rec.get("sig_alg") == "ed25519":
            carried = rec.get("public_key") or ""
            try:
                if not ed25519_verify(base64.b64decode(carried),
                                      base64.b64decode(str(rec.get("sig") or "")),
                                      str(rec.get("sha256")).encode()):
                    errs.append("bad_signature")
            except Exception:
                errs.append("bad_signature")
            pinned_path = os.environ.get("GAMA_L_PROOF_PUBKEY")
            if pinned_path and os.path.exists(pinned_path):
                want = open(pinned_path, "rb").read()
                want = want if len(want) == 32 else bytes.fromhex(
                    want.decode("utf-8", "ignore").strip())
                try:
                    if base64.b64decode(carried) != want:
                        errs.append("wrong_signer")
                except Exception:
                    errs.append("wrong_signer")
        elif rec.get("sig") and not os.environ.get("GAMA_L_PROOF_KEY"):
            warnings.append("signature_not_checked(no_key)")
        cosigs = rec.get("cosigs") or []
        seen_keys = set()
        if rec.get("sig_alg") == "ed25519" and rec.get("public_key"):
            seen_keys.add(hashlib.sha256(base64.b64decode(rec["public_key"])).hexdigest()[:16])
        for index, extra in enumerate(cosigs, 1):
            if not isinstance(extra, dict):
                errs.append("cosig_%d:not_an_object" % index)
                continue
            try:
                ok_extra = ed25519_verify(base64.b64decode(extra.get("public_key") or ""),
                                          base64.b64decode(extra.get("sig") or ""),
                                          digest.encode())
            except Exception:
                ok_extra = False
            if not ok_extra:
                errs.append("cosig_%d:bad_signature" % index)
            else:
                seen_keys.add(str(extra.get("key_id") or ""))
        if require_signers and len(seen_keys) < int(require_signers):
            errs.append("need_%d_signers" % int(require_signers))
        errs.extend(check_witnesses(rec, digest))
        if errs:
            bad.append({"index": index, "name": rec.get("name"), "errors": errs})
        prev = str(rec.get("sha256") or digest)
    return {"ok": not bad, "records": len(records), "bad": bad, "warnings": sorted(set(warnings))}


def countersign_file(path: str, witness: str | None = None, identity: str | None = None) -> dict:
    url = witness or DEFAULT_WITNESS
    records = load_records(path)
    signed = 0
    problems = []
    for index, rec in enumerate(records, 1):
        digest = str(rec.get("sha256") or record_hash(rec))
        if rec.get("witnesses"):
            continue
        body = json.dumps({"receipt_hash": digest}).encode()
        request = urllib.request.Request(url, data=body, method="POST",
                                        headers={"content-type": "application/json",
                                                 "user-agent": "gama-l receipt countersign"})
        try:
            with urllib.request.urlopen(request, timeout=25) as response:
                answer = json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            problems.append({"index": index, "error": "HTTP %s" % exc.code}); continue
        except Exception as exc:                      # noqa: BLE001 - report, do not hide
            problems.append({"index": index, "error": str(exc)[:120]}); continue
        entry = answer.get("witness") or {}
        if not answer.get("ok") or not entry.get("sig"):
            problems.append({"index": index, "error": "witness refused"}); continue
        if identity:
            entry["identity"] = identity
        rec.setdefault("witnesses", []).append(entry)
        signed += 1
    if signed:
        _write_records(path, records)
    return {"ok": not problems, "signed": signed, "witness": url, "problems": problems}


def wrap_mandate(path: str, out: str | None = None) -> dict:
    """Wrap mandate receipts ({"body", "hash"}) into gamai.receipt/1 envelopes."""
    raw = load_records(path)
    envelopes = []
    for item in raw:
        if not isinstance(item, dict) or "hash" not in item:
            return {"ok": False, "error": "not_a_mandate_receipt", "seen_keys": sorted(list(item)[:8])}
        body = {k: v for k, v in item.items() if k not in ("hash", "sig", "witnesses")}
        env = {
            "schema": "gamai.receipt/1",
            "subject": {"kind": "mandate", "body": body},
            "hashes": {"mandate": item.get("hash")},
            "coverage": "observed",
            "issuer": {"tool": "gama-l receipt wrap", "version": "1"},
        }
        env["receipt_hash"] = hashlib.sha256(_canon(env).encode()).hexdigest()
        env["witnesses"] = []
        envelopes.append(env)
    payload = envelopes[0] if len(envelopes) == 1 else envelopes
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=1, ensure_ascii=False)
    return {"ok": True, "wrapped": len(envelopes), "out": out, "first_hash": envelopes[0]["receipt_hash"][:16]}


# --------------------------------------------------------------------------- ledger audit
def audit_file(path: str, anchor_path: str | None = None) -> dict:
    """Check a ledger as a book: every hash, the chain, the sequence numbers, and an anchor.

    `seq` is what catches an excised record: a hash chain that lost its tail is still a valid
    chain, but its numbering no longer runs 1..N and its head no longer matches the anchor.
    """
    records = load_records(path)
    problems = []
    prev = "GENESIS"
    for index, rec in enumerate(records, 1):
        digest = record_hash(rec)
        if digest != str(rec.get("sha256", "")):
            problems.append({"index": index, "error": "hash_mismatch"})
        if rec.get("prev") != prev:
            problems.append({"index": index, "error": "chain"})
        seq = rec.get("seq")             # ledgers written before numbering existed have none
        if seq is not None and int(seq) != index:
            problems.append({"index": index, "error": "seq", "got": seq, "expected": index})
        prev = str(rec.get("sha256") or digest)
    head = records[-1].get("sha256") if records else "GENESIS"
    result = {"ok": not problems, "records": len(records), "head": head,
              "problems": problems[:20], "problem_count": len(problems)}
    if anchor_path:
        try:
            anchor = json.loads(open(anchor_path, encoding="utf-8").read())
        except (OSError, ValueError) as exc:
            return dict(result, ok=False, anchor_error=str(exc))
        if anchor.get("head") and anchor["head"] != head:
            result["ok"] = False
            result["problems"].append({"error": "head_changed", "anchor": anchor["head"], "now": head})
            result["problem_count"] += 1
        if anchor.get("count") is not None and int(anchor["count"]) > len(records):
            result["ok"] = False
            result["problems"].append({"error": "truncated", "anchor": anchor["count"],
                                       "now": len(records)})
            result["problem_count"] += 1
    return result


# --------------------------------------------------------------------------- second signature
def cosign_file(path: str, seed: bytes, role: str = "approver") -> dict:
    """Add a second signature over each record's hash, without touching the hash itself.

    Two keys on one record is the accounting "four eyes" rule: the executor signs when it writes,
    the approver signs afterwards, and a verifier can require both.
    """
    import base64
    records = load_records(path)
    public = ed25519_public_key(seed)
    key_id = hashlib.sha256(public).hexdigest()[:16]
    added = 0
    for rec in records:
        # Sign the hash this record *should* have, not the one it carries: a tampered `sha256`
        # must not be able to get itself countersigned.
        digest = record_hash(rec)
        cosigs = rec.setdefault("cosigs", [])
        if any(c.get("key_id") == key_id for c in cosigs if isinstance(c, dict)):
            continue
        cosigs.append({"sig_alg": "ed25519", "role": role, "key_id": key_id,
                       "public_key": base64.b64encode(public).decode(),
                       "sig": base64.b64encode(ed25519_sign(seed, digest.encode())).decode()})
        added += 1
    if added:
        _write_records(path, records)
    return {"ok": added > 0 or not records, "signed": added, "key_id": key_id,
            "records": len(records)}


# --------------------------------------------------------------------------- two ledgers
def diff_files(path_a: str, path_b: str) -> dict:
    """Compare two ledgers hash by hash: the shared prefix, the first disagreement, the extras.

    The useful question is rarely "are they equal" but "where do they part": a copy that was extended
    shares its whole history, and a copy that was rewritten diverges at the first edited record.
    """
    a = load_records(path_a)
    b = load_records(path_b)
    common = 0
    for left, right in zip(a, b):
        if str(left.get("sha256")) != str(right.get("sha256")):
            break
        common += 1
    only_a = [{"index": index, "id": rec.get("id"), "name": rec.get("name"),
               "sha256": rec.get("sha256")} for index, rec in enumerate(a[common:], common + 1)]
    only_b = [{"index": index, "id": rec.get("id"), "name": rec.get("name"),
               "sha256": rec.get("sha256")} for index, rec in enumerate(b[common:], common + 1)]
    return {"identical": common == len(a) == len(b),
            "common_prefix": common,
            "length_a": len(a), "length_b": len(b),
            "first_divergence": common + 1 if common < min(len(a), len(b)) else None,
            "only_in_a": only_a[:20], "only_in_b": only_b[:20],
            "only_in_a_count": len(only_a), "only_in_b_count": len(only_b)}


# --------------------------------------------------------------------------- merging copies
def merge_files(path_a: str, path_b: str, out_path: str, seed: bytes | None = None) -> dict:
    """Merge two copies when one is an extension of the other, and refuse when they diverged.

    A merge that silently picks a side is how two histories become one lie. This one only accepts the
    case that is decidable from the hashes — the same prefix, then more records on one side — writes
    the longer ledger, and returns a proof naming both heads and the shared prefix. Anything else is
    `merge_diverged`, with the index where the copies disagree.
    """
    a = load_records(path_a)
    b = load_records(path_b)
    # A record whose stored hash no longer matches its own content cannot be merged on trust: two
    # copies of it would agree with each other and disagree with the arithmetic.
    for name, records in (("a", a), ("b", b)):
        for index, record in enumerate(records, 1):
            if record_hash(record) != record.get("sha256"):
                return {"ok": False, "error": "merge_hash_mismatch", "side": name,
                        "index": index,
                        "note": "fix or discard this copy; a merge would carry a bad record forward"}
    common = 0
    for left, right in zip(a, b):
        if str(left.get("sha256")) != str(right.get("sha256")):
            break
        common += 1
    if common < min(len(a), len(b)):
        return {"ok": False, "error": "merge_diverged", "common_prefix": common,
                "first_divergence": common + 1,
                "note": "the copies disagree, so neither is an extension of the other"}
    if len(a) == len(b):
        longer, source = a, "identical"
    elif len(a) > len(b):
        longer, source = a, "a"
    else:
        longer, source = b, "b"
    _write_records(out_path, longer)
    proof = {"scheme": "gama-l.merge/1", "common_prefix": common,
             "base_head": a[common - 1]["sha256"] if common else "GENESIS",
             "head_a": a[-1]["sha256"] if a else "GENESIS",
             "head_b": b[-1]["sha256"] if b else "GENESIS",
             "merged_head": longer[-1]["sha256"] if longer else "GENESIS",
             "merged_count": len(longer), "taken_from": source,
             "at": __import__("time").strftime("%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime())}
    if seed is not None:
        public = ed25519_public_key(seed)
        proof.update({"sig_alg": "ed25519",
                      "key_id": hashlib.sha256(public).hexdigest()[:16],
                      "public_key": __import__("base64").b64encode(public).decode(),
                      "sig": __import__("base64").b64encode(
                          ed25519_sign(seed, _merge_bytes(proof))).decode()})
    return {"ok": True, "proof": proof, "written": out_path}


def _merge_bytes(proof: dict) -> bytes:
    return ("%s|%s|%s|%d" % (proof["head_a"], proof["head_b"], proof["merged_head"],
                             int(proof["merged_count"]))).encode()


def verify_merge(proof: dict, merged_path: str, public_key: bytes | None = None) -> dict:
    """Check a merge proof against the ledger it produced."""
    records = load_records(merged_path)
    head = records[-1]["sha256"] if records else "GENESIS"
    problems = []
    if head != proof.get("merged_head"):
        problems.append("merged_head_mismatch")
    if len(records) != int(proof.get("merged_count", -1)):
        problems.append("merged_count_mismatch")
    if proof.get("sig_alg") == "ed25519":
        try:
            ok = ed25519_verify(__import__("base64").b64decode(proof.get("public_key") or ""),
                                __import__("base64").b64decode(proof.get("sig") or ""),
                                _merge_bytes(proof))
        except Exception:
            ok = False
        if not ok:
            problems.append("bad_signature")
        if public_key is not None:
            try:
                if __import__("base64").b64decode(proof.get("public_key") or "") != public_key:
                    problems.append("wrong_signer")
            except Exception:
                problems.append("wrong_signer")
    return {"ok": not problems, "problems": problems, "head": head,
            "count": len(records), "taken_from": proof.get("taken_from")}
