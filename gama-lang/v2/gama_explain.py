"""Turning a verifier's error code into what it means and what to do about it.

A verifier that says `head_changed` is technically correct and practically useless to the person
holding the ledger. This module keeps one sentence per code — what was being checked, what failed —
and one command that would settle it. The sentences are deliberately narrow: they describe the check,
not the world.

    explain(["head_changed", "bad_signature"])
    [{'code': 'head_changed', 'means': ..., 'next': ...}, ...]

An unknown code is reported as unknown rather than guessed.
"""
from __future__ import annotations

EXPLANATIONS = {
    # receipt chain
    "hash_mismatch": ("a receipt's contents no longer hash to the value stored next to them",
                      "gama-l receipt verify LEDGER --require-signature"),
    "chain": ("a receipt's `prev` does not point at the receipt before it, so the order was edited",
              "gama-l receipt audit LEDGER --anchor HEAD.json"),
    "missing_signature": ("the ledger is unsigned or uses the old HMAC, and a signature was required",
                         "gama-l receipt keygen .gama/receipt.key, then re-run the program"),
    "bad_signature": ("the Ed25519 signature does not verify over the bytes it covers",
                     "gama-l receipt verify LEDGER --require-signature, and check what wrote it"),
    "wrong_signer": ("the signature is valid but was made by a different key than the one you pinned",
                    "compare .gama/receipt.key.pub with GAMA_L_PROOF_PUBKEY"),
    "need_%d_signers": ("fewer distinct keys signed each receipt than you required",
                        "gama-l receipt cosign LEDGER --key approver.key --role approver"),
    # anchors
    "head_changed": ("the last receipt's hash differs from the anchored head: the ledger was extended "
                     "or rewritten after the anchor was taken",
                     "gama-l receipt audit LEDGER --anchor HEAD.json, then ask who holds the anchor"),
    "truncated": ("the ledger now has fewer receipts than the anchor recorded, so records were removed "
                  "from the end", "restore the ledger from a copy, then re-run the audit"),
    "seq": ("a receipt carries a position number that does not match its place in the file",
            "gama-l receipt audit LEDGER"),
    # fiscal chain
    "doc_id_mismatch": ("a document's stored id does not match its contents, so a field was edited",
                       "gama-l receipt doc-chain SEALED.jsonl"),
    "broken_chain": ("a document's `pih` does not name the document before it",
                    "gama-l receipt doc-chain SEALED.jsonl (check whether a document was inserted)"),
    "doc_id_reused": ("the same document id appears twice in the chain",
                     "gama-l receipt doc-chain SEALED.jsonl"),
    "number_reused": ("two documents share a number even though their ids differ",
                     "gama-l receipt doc-chain SEALED.jsonl"),
    # closing
    "close_not_amount": ("a receipt counted in the period has no `amount`/`currency`, so it cannot be "
                        "summed and is not silently treated as zero",
                        "fix the receipt or close a range that excludes it, and say which"),
    "close_float_amount": ("an amount is a float, an int or a bool where a decimal string belongs",
                          "write amounts as strings: amount: \"117.00\""),
    "close_scale": ("an amount has more decimals than the currency has minor units",
                   "round deliberately with gama_money, do not let the sum round for you"),
    "close_mixed_currency": ("one account holds two currencies and no conversion was given",
                            "close per currency, or convert first and record the rate"),
    "close_unknown_currency": ("the currency is not in ISO 4217 as this build knows it",
                              "add it to gama_money.MINOR_UNITS deliberately"),
    "close_chain_broken": ("a receipt in the period does not link to the one before it",
                          "gama-l receipt audit LEDGER"),
    "close_hash_mismatch": ("a receipt in the period no longer hashes to its own value",
                           "gama-l receipt audit LEDGER"),
    "close_wrong_ledger": ("the file holds journal entries, and close sums receipts",
                          "gama-l receipt journal-balance JOURNAL  (a journal is closed with journal-lock)"),
    "journal_wrong_file": ("journal-post was pointed at a receipts ledger, not at a journal",
                          "use a separate path for the journal, e.g. receipt journal-post journal.jsonl ENTRY.json"),
    "close_gap": ("the requested range does not continue the previous closing",
                 "close the missing range first, or pass the right --previous"),
    "close_prev_mismatch": ("the previous closing names a head that is not what this range starts after",
                           "check which ledger the previous closing belongs to"),
    "close_empty_period": ("there is nothing to close", "check the ledger path"),
    "close_range_outside": ("--from/--to fall outside the ledger", "check the ledger length first"),
    # packages and witnesses
    "head_mismatch": ("the witness recorded a different head than the ledger has now",
                     "gama-l receipt witness-check WITNESS --ledger LEDGER"),
    "count_mismatch": ("the witness recorded a different number of receipts than the ledger has now",
                       "the ledger was shortened or extended after the mark was taken"),
    "file_changed": ("a file in the package differs from the sha256 in its manifest",
                    "gama-l receipt verify-bundle FILE (or close-pack-verify DIR) and compare with "
                    "the copy you were sent"),
    "file_size_changed": ("a packaged file's size differs from the manifest",
                         "treat the package as altered; ask for a fresh copy"),
    "close_id_mismatch": ("the closing record was edited after it was signed or hashed",
                         "gama-l receipt close-verify CLOSE --ledger LEDGER"),
    "diverged": ("the two ledgers share a prefix and then disagree: the first edited record is at "
                 "`first_divergence`", "compare only_in_a / only_in_b in the same output"),
    "only_in_a": ("records exist in the first ledger that the second does not have",
                  "decide which copy is authoritative before merging them"),
    "only_in_b": ("records exist in the second ledger that the first does not have",
                  "a ledger that is only extended shows this with an empty only_in_a"),
    "close_unbalanced": ("the period's debits and credits do not cancel, so there is no trial balance",
                        "fix the export (or the mapping) and re-import; do not round a plug"),
    "import_bad_map": ("the mapping does not say which column is which, or how numbers are written",
                       "name `delimiter`, `decimal`, `thousands` and `columns.amount` in the map"),
    "import_empty": ("the file has no data rows", "check the delimiter and the header"),
    "period_locked": ("the month is closed; a new entry inside it would change a balance somebody "
                      "already signed", "post into the next open period, or unlock deliberately"),
    "journal_unbalanced": ("the entry's debits and credits do not cancel",
                           "fix the lines; a journal does not take a rounding plug"),
    "journal_bad_line": ("a line has both a debit and a credit, or neither",
                         "one line, one side"),
    "journal_scale": ("an amount has more decimals than the currency allows",
                      "round with gama_money before posting"),
    "total_mismatch": ("the closing's total is not what its receipts add up to",
                      "gama-l receipt close-verify CLOSE --ledger LEDGER"),
}


def explain(problems) -> list:
    """Explain each problem; keep the order the verifier reported them in."""
    out = []
    for item in problems or []:
        code = item.get("error") if isinstance(item, dict) else str(item)
        code = str(code)
        base = code.split(":", 1)[0]
        if base.startswith("cosig_") and code.endswith("bad_signature"):
            base = "bad_signature"
        if code.startswith("need_") and code.endswith("_signers"):
            base = "need_%d_signers"
        entry = EXPLANATIONS.get(code) or EXPLANATIONS.get(base)
        if entry is None and code.endswith("_mismatch") and code[:5] == "close":
            entry = ("a field of the closing does not match what the receipts recompute to",
                     "gama-l receipt close-verify CLOSE --ledger LEDGER")
        out.append({"code": code,
                    "means": entry[0] if entry else "no explanation recorded for this code",
                    "next": entry[1] if entry else "gama-l receipt verify (report this code)"})
    return out


def to_lines(problems) -> list:
    """One printable line per problem: code, what it means, and the command that settles it."""
    return ["%s: %s  ->  %s" % (item["code"], item["means"], item["next"])
            for item in explain(problems)]
