#!/usr/bin/env bash
# The agent half of the demo, against a real model (DeepSeek by default).
#   GAMA_L_ASK_URL=https://api.deepseek.com GAMA_L_ASK_MODEL=deepseek-chat \
#   GAMA_L_ASK_KEY=... bash docs/demo-agent.sh
set -u
GAMA="${GAMA:-gama-l}"
WORK="$(mktemp -d /tmp/gama-agent-demo.XXXXXX)"
cd "$WORK" || exit 1
export GAMA_L_PROOF_LEDGER="$WORK/ledger.jsonl"
export GAMA_L_REQUIRE_CAPS=1
export GAMA_L_REQUIRE_GATE=1
say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }

say "a typed inference: the record declaration is the schema"
cat > infer.gm <<'EOF'
record Ticket {
  id: Text,
  customer: Text,
  amount: Decimal,
  urgent: Bool
}
grant model
let t = infer Ticket "Invoice 2026-001 for KRIVAJA METALI, net 27939.60 BAM, not urgent"
print t
print t.amount * 1.17
EOF
"$GAMA" run infer.gm

say "an agent loop: the model picks a declared tool, the gate checks the call first"
cat > agent.gm <<'EOF'
tool lookup_price(sku: Text) -> Decimal {
  if sku == "A" { return 199.00 }
  return 249.00
}
grant model
grant tool.lookup_price
print agent("What does sku A cost? Use the tool, then answer.", 3)
EOF
"$GAMA" run agent.gm

say "a refused call leaves a receipt: proof of what did not happen"
cat > deny.gm <<'EOF'
tool shell(cmd: Text) -> Text {
  return "ran"
}
grant tool.shell
print shell("rm -rf /")
EOF
"$GAMA" run deny.gm || true
"$GAMA" receipt verify "$WORK/ledger.jsonl"

say "done"
echo "workdir: $WORK"
