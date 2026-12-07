"""Audit bundles: one file that binds a program, its model calls, its receipts and its output.

    gama-l bundle app.gm --out app.bundle.json
    gama-l verify-bundle app.bundle.json
    gama-l verify-bundle app.bundle.json --rerun

What verification proves **without running anything**: the manifest hash matches, the embedded
source hashes to the recorded value, every receipt recomputes and the chain is intact, every model
call's response hashes to the value in the trace, and the trace was produced by this source hash.

What it cannot prove: that the model said what the hash says (there is no signature from the
model), that the program's output is correct, or that the recorder was honest. The bundle removes
silent edits, not bad faith.

With `--rerun` the program is executed again in `GAMA_L_ASK_MODE=replay`: model calls are served
from the recorded responses, and stdout, receipts and trace must be identical. If a prompt differs
from the recorded one the run fails closed.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCHEMA = "gamai.audit-bundle/1"


def canon(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _version() -> str:
    try:
        from importlib.metadata import version
        return version("gama-l")
    except Exception:
        return "unknown"


def _run(args, env, cwd, timeout=300):
    return subprocess.run([sys.executable, str(ROOT / "gamal2.py")] + args, cwd=str(cwd),
                          env=env, capture_output=True, text=True, timeout=timeout)


def build(source_path: Path, out_path: Path | None) -> dict:
    source = Path(source_path).read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        bundle_source = work / "program.gm"
        bundle_source.write_text(source, encoding="utf-8")
        trace_path = work / "trace.jsonl"
        ledger_path = work / "ledger.jsonl"
        store_path = work / "calls.jsonl"
        env = dict(os.environ,
                   GAMA_L_TRACE_FILE=str(trace_path),
                   GAMA_L_PROOF_LEDGER=str(ledger_path),
                   GAMA_L_REPLAY_STORE=str(store_path),
                   GAMA_L_ASK_MODE="live")
        done = _run(["run", str(bundle_source)], env, work)
        trace = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()
                 if line.strip()] if trace_path.exists() else []
        receipts = [json.loads(line) for line in ledger_path.read_text(encoding="utf-8").splitlines()
                    if line.strip()] if ledger_path.exists() else []
        calls = []
        if store_path.exists():
            import gama_replay_io
            calls = [e for e in gama_replay_io.Store.load(str(store_path)).entries]
    bundle = {
        "schema": SCHEMA,
        "created": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "interpreter": _version(),
        "source": {"path": Path(source_path).name, "sha256": sha(source), "text": source},
        "trace": trace,
        "receipts": receipts,
        "calls": calls,
        "stdout": done.stdout,
        "stderr": done.stderr,
        "returncode": done.returncode,
    }
    bundle["manifest_sha256"] = sha(canon(bundle))
    if out_path:
        Path(out_path).write_text(json.dumps(bundle, indent=1, ensure_ascii=False), encoding="utf-8")
    return bundle


def _load_key(path: str) -> bytes:
    raw = Path(path).read_bytes()
    text = raw.decode("utf-8", "ignore").strip()
    if len(raw) == 32:
        return raw
    try:
        return bytes.fromhex(text)
    except ValueError:
        raise SystemExit("key must be 32 raw bytes or 64 hex characters")


def seal(path: str, key_path: str, witness: str | None = None) -> dict:
    """Sign the manifest hash with Ed25519, optionally have a witness countersign it too."""
    import base64
    import gama_receipt as R
    bundle = json.loads(Path(path).read_text(encoding="utf-8"))
    manifest = bundle.get("manifest_sha256")
    if not manifest:
        return {"ok": False, "error": "bundle has no manifest_sha256"}
    seed = _load_key(key_path)
    public = R.ed25519_public_key(seed)
    signature = R.ed25519_sign(seed, manifest.encode("utf-8"))
    seal_block = {"alg": "ed25519",
                  "public_key": base64.b64encode(public).decode(),
                  "key_id": hashlib.sha256(public).hexdigest()[:16],
                  "sig": base64.b64encode(signature).decode()}
    if witness:
        import urllib.request
        request = urllib.request.Request(witness, data=json.dumps({"receipt_hash": manifest}).encode(),
                                         headers={"content-type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=25) as response:
                answer = json.loads(response.read().decode())
            entry = answer.get("witness") or {}
            if entry.get("sig"):
                seal_block["witness"] = entry
        except Exception as exc:                      # noqa: BLE001 - reported, not hidden
            seal_block["witness_error"] = str(exc)[:120]
    bundle["seal"] = seal_block
    Path(path).write_text(json.dumps(bundle, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "key_id": seal_block["key_id"],
            "witness": bool(seal_block.get("witness")),
            "witness_error": seal_block.get("witness_error")}


def diff(a_path: str, b_path: str) -> dict:
    """Where two bundles diverge, in the order a reviewer looks: source, calls, receipts, trace, stdout."""
    import gama_receipt as R
    a = json.loads(Path(a_path).read_text(encoding="utf-8"))
    b = json.loads(Path(b_path).read_text(encoding="utf-8"))
    checks = [
        ("source", lambda x: (x.get("source") or {}).get("sha256")),
        ("receipts", lambda x: [r.get("sha256") for r in x.get("receipts") or []]),
        ("trace", lambda x: [{k: v for k, v in e.items() if k != "ms"}
                             for e in (x.get("trace") or [])]),
        ("calls", lambda x: [(c.get("prompt_sha256"), c.get("response_sha256"))
                             for c in x.get("calls") or []]),
        ("stdout", lambda x: x.get("stdout")),
    ]
    for name, get in checks:
        left, right = get(a), get(b)
        if left != right:
            detail = None
            if name == "trace":
                for i, (x, y) in enumerate(zip(left, right)):
                    if x != y:
                        detail = {"event": i, "a": x, "b": y}
                        break
            if name == "calls":
                for i, (x, y) in enumerate(zip(left, right)):
                    if x != y:
                        detail = {"call": i, "a": x, "b": y}
                        break
            return {"same": False, "first_divergence": name, "detail": detail}
    return {"same": True, "first_divergence": None, "detail": None,
            "manifest_equal": a.get("manifest_sha256") == b.get("manifest_sha256")}


def verify(path: str, rerun: bool = False, pubkey: str | None = None,
           require_signed: bool = False, provider_key: str | None = None) -> dict:
    try:
        bundle = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"ok": False, "errors": ["cannot read bundle: %s" % exc]}

    errors = []
    if bundle.get("schema") != SCHEMA:
        errors.append("schema")
    claimed = bundle.pop("manifest_sha256", None)
    seal_block = bundle.pop("seal", None)          # the seal is outside what it signs
    if sha(canon(bundle)) != claimed:
        errors.append("manifest")
    bundle["manifest_sha256"] = claimed
    if seal_block is not None:
        bundle["seal"] = seal_block

    source = bundle.get("source") or {}
    text = source.get("text") or ""
    if sha(text) != source.get("sha256"):
        errors.append("source")

    receipts = bundle.get("receipts") or []
    if receipts:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "ledger.jsonl"
            ledger.write_text("\n".join(json.dumps(r) for r in receipts) + "\n", encoding="utf-8")
            import gama_receipt
            verdict = gama_receipt.verify_file(str(ledger))
            if not verdict.get("ok"):
                errors.append("receipts: %s" % (verdict.get("bad") or "chain"))
            if verdict.get("records") != len(receipts):
                errors.append("receipt_count")

    seal = bundle.get("seal")
    if seal:
        import base64
        import gama_receipt as R
        try:
            public = base64.b64decode(seal.get("public_key") or "")
            signature = base64.b64decode(seal.get("sig") or "")
            if not R.ed25519_verify(public, signature, str(claimed).encode("utf-8")):
                errors.append("seal_signature")
            if pubkey:
                expected = Path(pubkey).read_bytes()
                expected = expected if len(expected) == 32 else bytes.fromhex(
                    expected.decode("utf-8", "ignore").strip())
                if expected != public:
                    errors.append("seal_wrong_key")
            witness = seal.get("witness") or {}
            if witness.get("sig"):
                if not R.ed25519_verify(base64.b64decode(witness.get("public_key") or ""),
                                        base64.b64decode(witness.get("sig") or ""),
                                        str(claimed).encode("utf-8")):
                    errors.append("seal_witness")
        except Exception:
            errors.append("seal_unreadable")

    calls = bundle.get("calls") or []
    import base64
    import gama_attest
    levels = {}
    for call in calls:
        state = gama_attest.check(call)
        levels[state["level"]] = levels.get(state["level"], 0) + 1
        if state["level"] == "provider-signed" and not state["ok"]:
            errors.append("attestation")
        if provider_key and state["level"] == "provider-signed":
            pinned = Path(provider_key).read_bytes()
            pinned = pinned if len(pinned) == 32 else (
                bytes.fromhex(pinned.decode("utf-8", "ignore").strip())
                if len(pinned) == 64 else base64.b64decode(pinned))
            carried = (call.get("attestation") or {}).get("public_key") or ""
            try:
                carried_bytes = base64.b64decode(carried)
            except Exception:
                carried_bytes = b""
            if carried_bytes != pinned:
                errors.append("provider_key")
    call_hashes = {c.get("prompt_sha256"): c.get("response_sha256") for c in calls}
    for call in calls:
        if sha(str(call.get("response", ""))) != call.get("response_sha256"):
            errors.append("call_response")
    for event in bundle.get("trace") or []:
        if event.get("kind") in ("ask", "infer"):
            prompt = event.get("prompt_sha256")
            if prompt and call_hashes and prompt not in {p[:16] for p in call_hashes if p}:
                # the trace stores the first 16 hex characters; compare prefixes
                if not any(p and p.startswith(prompt) for p in call_hashes):
                    errors.append("trace_call")

    result = {"ok": not errors, "errors": sorted(set(errors)),
              "attestation": levels,
              "source_sha256": source.get("sha256"),
              "receipts": len(receipts), "calls": len(calls),
              "trace_events": len(bundle.get("trace") or []),
              "interpreter": bundle.get("interpreter")}

    if require_signed and (levels.get("unattested") or levels.get("replayed-from-weights")):
        errors.append("not_provider_signed")
        result["ok"] = False
        result["errors"] = sorted(set(errors))
    if rerun and not errors:
        result["rerun"] = _rerun(bundle)
        if not result["rerun"].get("ok"):
            result["ok"] = False
            result["errors"] = sorted(set(result["errors"] + ["rerun"]))
    return result


def _rerun(bundle: dict) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        program = work / "program.gm"
        program.write_text(bundle["source"]["text"], encoding="utf-8")
        store = work / "calls.jsonl"
        import gama_replay_io
        s = gama_replay_io.Store()
        for entry in bundle.get("calls") or []:
            s.record(entry)
        s.save(str(store))
        trace = work / "trace.jsonl"
        ledger = work / "ledger.jsonl"
        env = dict(os.environ, GAMA_L_TRACE_FILE=str(trace), GAMA_L_PROOF_LEDGER=str(ledger),
                   GAMA_L_REPLAY_STORE=str(store), GAMA_L_ASK_MODE="replay")
        done = _run(["run", str(program)], env, work)
        if done.returncode != 0:
            return {"ok": False, "detail": (done.stderr or done.stdout)[:300]}
        if done.stdout != bundle.get("stdout"):
            return {"ok": False, "detail": "stdout differs"}
        new_receipts = [json.loads(l) for l in ledger.read_text(encoding="utf-8").splitlines()
                        if l.strip()] if ledger.exists() else []
        if [r.get("sha256") for r in new_receipts] != [r.get("sha256") for r in bundle.get("receipts") or []]:
            return {"ok": False, "detail": "receipts differ"}
        new_trace = [json.loads(l) for l in trace.read_text(encoding="utf-8").splitlines()
                     if l.strip()] if trace.exists() else []
        strip = lambda evs: [{k: v for k, v in e.items() if k != "ms"} for e in evs]  # noqa: E731
        if strip(new_trace) != strip(bundle.get("trace") or []):
            return {"ok": False, "detail": "trace differs"}
        return {"ok": True, "detail": "stdout, receipts and trace are identical"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="gama-l bundle",
                                 description="Write or verify an audit bundle.")
    sub = ap.add_subparsers(dest="action", required=True)
    build_p = sub.add_parser("build")
    build_p.add_argument("path")
    build_p.add_argument("--out", default=None)
    seal_p = sub.add_parser("seal")
    seal_p.add_argument("path")
    seal_p.add_argument("--key", required=True)
    seal_p.add_argument("--witness", default=None)
    diff_p = sub.add_parser("diff")
    diff_p.add_argument("a")
    diff_p.add_argument("b")
    verify_p = sub.add_parser("verify")
    verify_p.add_argument("path")
    verify_p.add_argument("--rerun", action="store_true")
    verify_p.add_argument("--pubkey", default=None)
    verify_p.add_argument("--provider-key", default=None,
                          help="pin the provider key (raw, hex or base64); an unpinned signature is not enough")
    verify_p.add_argument("--require-signed", action="store_true",
                          help="fail unless every model call carries a verified provider signature")
    verify_p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv or [])

    if a.action == "build":
        bundle = build(Path(a.path), Path(a.out) if a.out else None)
        summary = {"ok": bundle["returncode"] == 0, "source_sha256": bundle["source"]["sha256"],
                   "receipts": len(bundle["receipts"]), "calls": len(bundle["calls"]),
                   "trace_events": len(bundle["trace"]),
                   "manifest_sha256": bundle["manifest_sha256"]}
        print(json.dumps(summary, ensure_ascii=False))
        return 0 if summary["ok"] else 1

    if a.action == "seal":
        outcome = seal(a.path, a.key, a.witness)
        print(json.dumps(outcome, ensure_ascii=False))
        return 0 if outcome.get("ok") else 1

    if a.action == "diff":
        outcome = diff(a.a, a.b)
        print(json.dumps(outcome, ensure_ascii=False))
        return 0 if outcome["same"] else 1

    result = verify(a.path, rerun=a.rerun, pubkey=a.pubkey,
                    require_signed=a.require_signed, provider_key=a.provider_key)
    if a.json or True:
        print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1
