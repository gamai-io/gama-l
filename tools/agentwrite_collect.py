#!/usr/bin/env python3
"""Collect agentwrite runs into the repository: files by arm/model, one combined log.

    python3 tools/agentwrite_collect.py --arm zero-shot --model codex --from /tmp/aw-zs-codex

Copies the .gm files to examples/agent-written/<arm>/<model>/ and appends the run records (with
`arm` added) to examples/agent-written/log.jsonl. It refuses to overwrite a file with a different
hash: that would make the log and the tree disagree.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INTO = ROOT / "examples" / "agent-written"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", required=True, choices=["zero-shot", "with-guide"])
    ap.add_argument("--model", required=True)
    ap.add_argument("--from", dest="source", required=True)
    ap.add_argument("--into", default=str(INTO))
    a = ap.parse_args(argv)
    src = Path(a.source)
    into = Path(a.into)
    target = into / a.arm / a.model
    target.mkdir(parents=True, exist_ok=True)
    log_path = into / "log.jsonl"
    copied, kept = 0, 0
    for gm in sorted(src.glob("*.gm")):
        destination = target / gm.name
        data = gm.read_bytes()
        if destination.exists():
            if hashlib.sha256(destination.read_bytes()).hexdigest() != hashlib.sha256(data).hexdigest():
                raise SystemExit("refusing to overwrite %s with a different hash" % destination)
            kept += 1
            continue
        shutil.copyfile(gm, destination)
        copied += 1
    existing = set()
    if log_path.exists():
        for line in log_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                existing.add((r.get("arm"), r.get("model"), r.get("task"), r.get("at")))
    records = []
    source_log = src / "log.jsonl"
    if source_log.exists():
        for line in source_log.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            record["arm"] = a.arm
            record["model"] = a.model
            if "zero_shot" not in record:
                record["zero_shot"] = a.arm == "zero-shot"
            if (record.get("arm"), record.get("model"), record.get("task"),
                    record.get("at")) in existing:
                continue
            records.append(record)
        with log_path.open("a", encoding="utf-8") as fh:
            for record in records:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(json.dumps({"arm": a.arm, "model": a.model, "copied": copied, "kept": kept,
                      "records": len(records), "dir": str(target)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
