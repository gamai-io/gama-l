#!/usr/bin/env bash
# Two runs against the fixture: the receipt must be reused, not duplicated.
set -u
cd "$(dirname "$0")"
export GAMA_L_DB="$(pwd)/kupdob_demo.sqlite"
LEDGER="${TMPDIR:-/tmp}/gama-l-erp-proofs.jsonl"
rm -f "$LEDGER"
export GAMA_L_PROOF_LEDGER="$LEDGER"

echo "== run 1"
gama-l run invoice_erp.gm
echo
echo "== run 2 (same data: the same receipt, no new line)"
gama-l run invoice_erp.gm
echo
echo "== ledger"
wc -l "$LEDGER" | awk '{print $1 " receipt(s)"}'
echo
echo "== verify offline, different process"
gama-l receipt verify "$LEDGER"
