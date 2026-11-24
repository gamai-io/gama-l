#!/usr/bin/env bash
# Two-minute tour: run, check, and a provable computation.
#   ./examples/01-quickstart.sh
set -euo pipefail

tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT

printf 'print "Zdravo iz GAMA-L 2"\n' > "$tmp/hello.gm"
out=$(gama-l run "$tmp/hello.gm")
printf 'run   -> %s\n' "$out"
[ "$out" = "Zdravo iz GAMA-L 2" ] || { echo "FAIL: unexpected output"; exit 1; }

gama-l check "$tmp/hello.gm" >/dev/null
echo "check -> OK"

cat > "$tmp/proof.gm" <<'GM'
let total = 117.00
prove invoice = { invoice: "MOCK-2026-001", count: 1, total: total }
print invoice
verify invoice
GM

gama-l run "$tmp/proof.gm" | tail -2 | python3 -c '
import json,sys
lines=[l for l in sys.stdin if l.strip()]
proof=json.loads(lines[0]); verdict=json.loads(lines[1])
print("proof ->", proof["sha256"][:16] + "...", "| verify ->", verdict["ok"])
assert verdict["ok"] is True
assert verdict["expected"] == proof["sha256"]
'

# changing the value must change the hash
sed 's/117.00/118.00/' "$tmp/proof.gm" > "$tmp/proof2.gm"
h1=$(gama-l run "$tmp/proof.gm" | head -1 | python3 -c 'import json,sys;print(json.load(sys.stdin)["sha256"])')
h2=$(gama-l run "$tmp/proof2.gm" | head -1 | python3 -c 'import json,sys;print(json.load(sys.stdin)["sha256"])')
[ "$h1" != "$h2" ] || { echo "FAIL: hash did not change"; exit 1; }
echo "tamper -> hash differs (${h1:0:8} vs ${h2:0:8})"

echo "OK: run, check, prove, verify, tamper-evident"
