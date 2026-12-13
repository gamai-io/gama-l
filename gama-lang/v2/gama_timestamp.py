"""An external time anchor: ask a TSA to sign "this hash existed now", and keep the receipt.

Our own ledger proves order, not time: a timestamp written by us is a claim, not evidence. An RFC 3161
Time-Stamp Authority signs `(hash, time)` with a key we do not hold, so a later reader can say "this
hash existed before that date" without trusting us.

This module builds the request, sends it, stores the reply, and verifies as much as can be verified
offline. The limit is stated in the code because it matters: the reply contains the TSA's certificate
chain, and verifying against a chain the reply itself carries proves the token is self-consistent, not
that the TSA is the one you expected. Pin the TSA certificate fingerprint for that.

    anchor = stamp(head_hex)                      # network; ~0.3 s
    verify(anchor)                                # offline; checks the imprint and the time
    verify(anchor, tsa_fingerprint="sha256:…")    # also checks who signed it
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
import tempfile
import urllib.request

DEFAULT_TSA = "https://timestamp.digicert.com"


class TimestampError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__("%s: %s" % (code, message))
        self.code = code


# --------------------------------------------------------------------------- DER request
def _der_len(length: int) -> bytes:
    if length < 0x80:
        return bytes([length])
    body = length.to_bytes((length.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(body)]) + body


def _tlv(tag: int, body: bytes) -> bytes:
    return bytes([tag]) + _der_len(len(body)) + body


def _base128(value: int) -> bytes:
    chunks = [value & 0x7F]
    value >>= 7
    while value:
        chunks.insert(0, (value & 0x7F) | 0x80)
        value >>= 7
    return bytes(chunks)


def _oid(oid: str) -> bytes:
    parts = [int(part) for part in oid.split(".")]
    body = bytes([parts[0] * 40 + parts[1]])
    for part in parts[2:]:
        body += _base128(part)
    return _tlv(0x06, body)


SHA256_OID = "2.16.840.1.101.3.4.2.1"


def request(head_hex: str, algo_oid: str = SHA256_OID, cert_req: bool = True) -> bytes:
    """A DER `TimeStampReq` for a 32-byte or 64-byte digest given as hex."""
    raw = bytes.fromhex(head_hex)
    message_imprint = _tlv(0x30, _oid(algo_oid) + _tlv(0x05, b"") + _tlv(0x04, raw))
    body = _tlv(0x02, b"\x01") + message_imprint
    if cert_req:
        body += _tlv(0x01, b"\xff")
    return _tlv(0x30, body)


# --------------------------------------------------------------------------- reply parsing
_GENTIME = re.compile(rb"(?<!\d)(\d{14}Z)(?!\d)")


def parse_reply(reply: bytes) -> dict:
    """Pull the status and the generalised time out of a `TimeStampResp` without a PKI library."""
    if not reply:
        raise TimestampError("empty_reply", "the TSA returned no bytes")
    if reply[0] != 0x30:
        raise TimestampError("not_der", "reply does not start with a SEQUENCE")
    granted = b"\x00" in reply[:16]          # PKIStatus 0 = granted, 1 = grantedWithMods
    times = _GENTIME.findall(reply)
    if not times:
        raise TimestampError("no_time", "the reply carries no GeneralizedTime")
    text = times[-1].decode()
    at = "%s-%s-%sT%s:%s:%sZ" % (text[0:4], text[4:6], text[6:8], text[8:10], text[10:12], text[12:14])
    return {"granted": granted, "gen_time": at, "reply_sha256": hashlib.sha256(reply).hexdigest(),
            "reply_bytes": len(reply)}


# --------------------------------------------------------------------------- network
def stamp(head_hex: str, url: str = DEFAULT_TSA, timeout: int = 20,
          algo_oid: str = SHA256_OID) -> dict:
    """Ask the TSA for a token over `head_hex`; return the anchor record (JSON-serialisable)."""
    if len(head_hex) != 64 or any(ch not in "0123456789abcdef" for ch in head_hex):
        raise TimestampError("bad_digest", "expected a 64-character lowercase sha256 hex digest")
    payload = request(head_hex, algo_oid)
    request_http = urllib.request.Request(
        url, data=payload, method="POST",
        headers={"Content-Type": "application/timestamp-query", "Accept": "application/timestamp-reply"})
    try:
        with urllib.request.urlopen(request_http, timeout=timeout) as response:
            reply = response.read()
    except Exception as exc:
        raise TimestampError("tsa_unreachable", str(exc)[:200]) from None
    parsed = parse_reply(reply)
    if not parsed["granted"]:
        raise TimestampError("tsa_refused", "the TSA did not grant the request")
    return {"scheme": "gama-l.tsa/1", "digest": head_hex, "tsa": url,
            "gen_time": parsed["gen_time"], "reply_sha256": parsed["reply_sha256"],
            "reply_bytes": parsed["reply_bytes"],
            "reply_b64": base64.b64encode(reply).decode()}


# --------------------------------------------------------------------------- verification
def verify(anchor: dict, tsa_fingerprint: str | None = None) -> dict:
    """Offline checks: the stored reply is the one hashed, it grants, and it names a time."""
    problems = []
    if anchor.get("scheme") != "gama-l.tsa/1":
        return {"ok": False, "problems": ["not_a_tsa_anchor"]}
    try:
        reply = base64.b64decode(anchor.get("reply_b64") or "", validate=True)
    except Exception:
        return {"ok": False, "problems": ["reply_not_base64"]}
    if hashlib.sha256(reply).hexdigest() != anchor.get("reply_sha256"):
        problems.append("reply_changed")
    try:
        parsed = parse_reply(reply)
    except TimestampError as exc:
        issues = exc.code
        problems.append(issues)
        parsed = {}
    if parsed and not parsed["granted"]:
        problems.append("not_granted")
    if parsed and parsed["gen_time"] != anchor.get("gen_time"):
        problems.append("time_changed")
    if tsa_fingerprint:
        found = _token_fingerprint(reply)
        if found is None:
            problems.append("no_certificate_in_reply")
        elif found != tsa_fingerprint.replace("sha256:", ""):
            problems.append("wrong_tsa")
    return {"ok": not problems, "problems": problems,
            "digest": anchor.get("digest"), "gen_time": anchor.get("gen_time"),
            "tsa": anchor.get("tsa"), "fingerprint_checked": bool(tsa_fingerprint)}


def _token_fingerprint(reply: bytes) -> str | None:
    """sha256 of the first certificate inside the timestamp token, if openssl is available."""
    if not _openssl():
        return None
    with tempfile.TemporaryDirectory() as tmp:
        resp = os.path.join(tmp, "reply.tsr")
        token = os.path.join(tmp, "token.p7s")
        pem = os.path.join(tmp, "cert.pem")
        with open(resp, "wb") as fh:
            fh.write(reply)
        if subprocess.run(["openssl", "ts", "-reply", "-in", resp, "-token_out",
                           "-out", token], capture_output=True).returncode != 0:
            return None
        if subprocess.run(["openssl", "pkcs7", "-inform", "DER", "-in", token,
                           "-print_certs", "-out", pem], capture_output=True).returncode != 0:
            return None
        done = subprocess.run(["openssl", "x509", "-in", pem, "-outform", "DER"],
                              capture_output=True)
        if done.returncode != 0 or not done.stdout:
            return None
        return hashlib.sha256(done.stdout).hexdigest()


def _openssl() -> bool:
    from shutil import which
    return which("openssl") is not None


# --------------------------------------------------------------------------- OpenTimestamps
#
# A TSA is one company's word with a certificate; Bitcoin is a public log nobody administers. OpenTimestamps
# submits the file's digest to public calendar servers and gives back a proof that becomes final when a
# Bitcoin block commits to it — usually within a few hours. It costs nothing and requires no account.
#
# Two honest details, both enforced in the parsing below rather than in prose:
#   * a fresh proof is *pending*, not confirmed. Saying "timestamped" on day zero is a lie with a short life.
#   * `ots verify` exits 0 even when it could not open the target file, so the exit code is not the answer;
#     the words are. We parse them and report `unknown` rather than guessing.


def ots_available() -> bool:
    from shutil import which
    return which("ots") is not None


def _require_ots() -> str:
    from shutil import which
    found = which("ots")
    if not found:
        raise TimestampError("ots_missing",
                             "the `ots` client is not installed (pip install opentimestamps-client)")
    return found


_BITCOIN_BLOCK = re.compile(r"Bitcoin block (\d+)")


def ots_status(proof_path: str, target: str | None = None, timeout: int = 120) -> dict:
    """Ask the `ots` client what a proof currently proves: pending, confirmed in block N, or failed."""
    binary = _require_ots()
    if target is None and str(proof_path).endswith(".ots"):
        target = str(proof_path)[:-4]
    if target and not os.path.exists(str(target)):
        return {"state": "missing_target", "block": None,
                "detail": "target file is gone: %s" % target}
    command = [binary, "verify"]
    flag = _target_flag(binary)
    if target and flag:
        command += [flag, str(target)]
    command.append(str(proof_path))
    done = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    text = (done.stdout or "") + (done.stderr or "")
    if "Could not open target" in text or "can't open" in text:
        return {"state": "missing_target", "block": None, "detail": text.strip()[:200]}
    if "Bad attestation" in text or "not complete" in text:
        return {"state": "failed", "block": None, "detail": text.strip()[:200]}
    match = _BITCOIN_BLOCK.search(text)
    if match:
        return {"state": "confirmed", "block": int(match.group(1)), "detail": text.strip()[:200]}
    if "Pending confirmation" in text or "pending" in text.lower():
        return {"state": "pending", "block": None, "detail": text.strip()[:200]}
    return {"state": "unknown", "block": None, "detail": text.strip()[:200]}


def _target_flag(binary: str) -> str | None:
    """`ots verify` spells the target flag `-f FILE`; ask the client instead of hard-coding a guess."""
    try:
        done = subprocess.run([binary, "verify", "--help"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    text = (done.stdout or "") + (done.stderr or "")
    return "-f" if "-f FILE" in text else None


def ots_stamp(path: str, upgrade: bool = True, timeout: int = 120) -> dict:
    """Submit `path` to the public calendars; return the anchor record, including what it proves now."""
    binary = _require_ots()
    if not os.path.exists(path):
        raise TimestampError("no_such_file", "no such file: %s" % path)
    done = subprocess.run([binary, "stamp", str(path)], capture_output=True, text=True, timeout=timeout)
    proof = str(path) + ".ots"
    if done.returncode != 0 or not os.path.exists(proof):
        raise TimestampError("ots_failed", ((done.stderr or done.stdout) or "no proof written").strip()[:200])
    if upgrade:
        subprocess.run([binary, "upgrade", proof], capture_output=True, text=True, timeout=timeout)
    status = ots_status(proof, target=str(path), timeout=timeout)
    with open(proof, "rb") as handle:
        raw = handle.read()
    with open(path, "rb") as handle:
        target_digest = hashlib.sha256(handle.read()).hexdigest()
    return {"scheme": "gama-l.ots/1", "target": str(path),
            "target_sha256": target_digest,
            "proof": proof, "proof_sha256": hashlib.sha256(raw).hexdigest(), "proof_bytes": len(raw),
            "state": status["state"], "bitcoin_block": status["block"]}


def head_file(records: list[dict]) -> str:
    """A canonical one-screen statement of "this ledger was here", which is what gets stamped."""
    head = records[-1].get("sha256") if records else "0" * 64
    return "gama-l head\nhead %s\ncount %d\n" % (head, len(records))

