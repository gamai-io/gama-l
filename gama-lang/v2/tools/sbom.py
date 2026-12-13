"""A CycloneDX SBOM for the wheel, generated from what we actually shipped.

It lists one component — this package — with the wheel's SHA-256 and its declared dependencies (none).
That is all a zero-dependency package has, and inventing a longer list would be worse than a short true
one. The release workflow publishes this file next to the wheel, so a buyer can check that the artefact
they installed is the artefact this says it is.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys
import uuid

SCHEMA = "http://cyclonedx.org/schema/bom-1.5.schema.json"


def wheel_digest(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(wheel: pathlib.Path) -> dict:
    data = wheel.read_bytes()
    name, version = "gama-l", wheel.name.split("-")[1] if wheel.name.count("-") >= 2 else "0.0.0"
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "$schema": SCHEMA,
        "serialNumber": "urn:uuid:%s" % uuid.uuid4(),
        "version": 1,
        "metadata": {
            "tools": [{"vendor": "gamai-io", "name": "gama-l sbom", "version": version}],
        },
        "components": [{
            "type": "library",
            "bom-ref": "pkg:pypi/%s@%s" % (name, version),
            "name": name,
            "version": version,
            "author": "gamai-io",
            "licenses": [{"license": {"id": "Apache-2.0"}}],
            "purl": "pkg:pypi/%s@%s" % (name, version),
            "hashes": [{"alg": "SHA-256", "content": hashlib.sha256(data).hexdigest()}],
            "properties": [
                {"name": "gama:wheel_bytes", "value": str(len(data))},
                {"name": "gama:dependencies", "value": "none (standard library only)"},
            ],
        }],
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="write a CycloneDX SBOM for a built wheel")
    parser.add_argument("wheel")
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    wheel = pathlib.Path(args.wheel)
    if not wheel.exists():
        print("sbom: no such wheel: %s" % wheel, file=sys.stderr)
        return 2
    document = build(wheel)
    out = pathlib.Path(args.out) if args.out else wheel.with_suffix(".cdx.json")
    out.write_text(json.dumps(document, indent=1) + "\n", encoding="utf-8")
    print("%s  %s" % (out, wheel_digest(wheel)[:16]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
