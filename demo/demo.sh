#!/bin/bash
# One everyday task end to end: check -> run (prove + verify) -> same hash on re-run.
# Exits non-zero if the proof hash is not reproduced or verify does not say ok:true.
set -euo pipefail
cd "$(dirname "$0")/.."
V2=gama-lang/v2
SRC=$V2/examples/invoice.gm

echo "GAMA-L demo | $(date -u '+%Y-%m-%dT%H:%M:%SZ') | $(python3 -V 2>&1)"

python3 "$V2/gamal2.py" check "$SRC"
H1=$(python3 "$V2/gamal2.py" run "$SRC" | tee /tmp/gama_run1.json | grep -o '"sha256": "[a-f0-9]*"' | cut -d'"' -f4)
H2=$(python3 "$V2/gamal2.py" run "$SRC" | tee /tmp/gama_run2.json | grep -o '"sha256": "[a-f0-9]*"' | cut -d'"' -f4)
OK=$(grep -c '"ok": true' /tmp/gama_run1.json || true)

echo "proof sha256 run1 = $H1"
echo "proof sha256 run2 = $H2"
[ "$H1" = "$H2" ] || { echo "FAIL: proof hash not deterministic"; exit 1; }
[ "$OK" -ge 1 ]   || { echo "FAIL: verify did not return ok:true"; exit 1; }
echo "PASS: deterministic proof + verify ok:true"
