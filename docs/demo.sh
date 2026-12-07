#!/usr/bin/env bash
# The whole product in about a minute, offline: no model, no network, no key.
#   bash docs/demo.sh
set -u
GAMA="${GAMA:-gama-l}"
WORK="$(mktemp -d /tmp/gama-demo.XXXXXX)"
cd "$WORK" || exit 1
say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }

say "version"
"$GAMA" --version

say "a .gm file is a test"
cat > case.gm <<'EOF'
assert(round(117.00 * 1.17, 2) == 136.89)
expect_eq(parse_currency("1.234,56"), 1234.56)
EOF
"$GAMA" test case.gm

say "debugger: break before line 3, inspect, continue"
cat > app.gm <<'EOF'
let total = 0
let a = 2
total = a * 21
print total
EOF
printf 'p a\nc\n' > cmds.txt
"$GAMA" debug app.gm --break 3 --commands cmds.txt

say "a receipt, verified by another process"
cat > post.gm <<'EOF'
prove doc.posted {
  invoice: "MOCK-2026-001",
  total: 117.00
}
verify doc.posted
EOF
export GAMA_L_PROOF_LEDGER="$WORK/ledger.jsonl"
"$GAMA" run post.gm
"$GAMA" receipt verify "$WORK/ledger.jsonl"

say "tamper one number: the verifier says no, exit 1"
sed -i 's/117.00/99999.99/' "$WORK/ledger.jsonl"
"$GAMA" receipt verify "$WORK/ledger.jsonl" || echo "exit $?"

say "audit bundle: build, verify offline, re-run without the model"
rm -f "$WORK/ledger.jsonl"
"$GAMA" bundle build post.gm --out post.bundle.json
"$GAMA" bundle verify post.bundle.json
"$GAMA" bundle verify post.bundle.json --rerun

say "done"
echo "workdir: $WORK"
