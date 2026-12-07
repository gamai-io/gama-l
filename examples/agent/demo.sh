#!/usr/bin/env bash
# One command: the offline path always runs; the live path runs only if a model endpoint is set.
set -u
cd "$(dirname "$0")"
LEDGER="${TMPDIR:-/tmp}/gama-agent-demo.jsonl"
rm -f "$LEDGER"
export GAMA_L_PROOF_LEDGER="$LEDGER"
export GAMA_L_REQUIRE_CAPS=1

echo "== 1. tool + posting + receipt (no network, no model)"
gama-l run agent_offline.gm

echo
echo "== 2. the auditor's command, in another process"
gama-l receipt verify "$LEDGER"

echo
if [ -n "${GAMA_L_ASK_URL:-}" ]; then
  echo "== 3. live: the model chooses a tool, the gate checks it first"
  gama-l run agent_live.gm
else
  echo "== 3. skipped: set GAMA_L_ASK_URL to run the live agent loop"
fi
