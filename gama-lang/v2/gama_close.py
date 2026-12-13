"""A closing record: a trial balance over the receipts, bound to the receipts that produced it.

A closing is the moment a book is summed and signed. The useful part is not the total — anyone can
add numbers — it is the binding: the closing names *which* receipts it summed (`from_index`, `to_index`,
`head`, `records_digest`) and *which closing came before it* (`prev_close`). An auditor who is shown
only the totals cannot tell whether a receipt was quietly dropped; an auditor who is shown those
fields can recompute the whole thing and find out.

What this refuses, on purpose:

    close_not_amount      a receipt whose value has no `amount`/`currency` (counting it as zero is
                          how a book quietly loses a row)
    close_float_amount    a float, int or bool where a decimal string belongs
    close_scale           more decimals than the currency has minor units
    close_mixed_currency  two currencies in one account and no conversion
    close_chain_broken    a record whose `prev` does not point at the record before it
    close_gap             a closing whose range does not continue the previous one

What it does not do: it does not prove the amounts are true, and it does not see receipts that were
never written. The docstring says so because a receipt that proves only the bytes must not be sold
as an audit opinion.
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import json
from decimal import Decimal, InvalidOperation

import gama_canon
import gama_money
import gama_receipt as R

SCHEME = "gama-l.close/1"
GENESIS = "0" * 64


class CloseError(ValueError):
    """A closing that must not be produced. `code` is stable and printable."""

    def __init__(self, code: str, message: str):
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message


def _amount_of(record: dict) -> tuple[str, str, str]:
    """(account, currency, amount as a decimal string) or a refusal."""
    value = record.get("value")
    if not isinstance(value, dict):
        raise CloseError("close_not_amount",
                         "receipt %s has no object value" % record.get("id", "?"))
    amount = value.get("amount")
    currency = value.get("currency")
    if amount is None or not currency:
        raise CloseError("close_not_amount",
                         "receipt %s has no amount/currency" % record.get("id", "?"))
    if isinstance(amount, bool) or isinstance(amount, (int, float)):
        raise CloseError("close_float_amount",
                         "receipt %s states %r, not a decimal string" % (record.get("id", "?"), amount))
    text = str(amount).strip()
    try:
        Decimal(text)
    except InvalidOperation:
        raise CloseError("close_not_amount",
                         "receipt %s amount %r is not a number" % (record.get("id", "?"), amount)) from None
    try:
        units = gama_money.minor_units(str(currency))
    except gama_money.MoneyError:
        raise CloseError("close_unknown_currency",
                         "receipt %s uses %r, which is not in ISO 4217" %
                         (record.get("id", "?"), currency)) from None
    if "." in text and len(text.split(".", 1)[1]) > units:
        raise CloseError("close_scale",
                         "receipt %s states %s %s, whose minor unit has %d decimals"
                         % (record.get("id", "?"), text, currency, units))
    account = value.get("account")
    return (str(account) if account is not None else "unassigned"), str(currency).upper(), text


def _records_digest(records: list) -> str:
    body = "".join(str(R.record_hash(rec)) for rec in records)
    return hashlib.sha256(body.encode()).hexdigest()


def _accounts(records: list) -> dict:
    totals: dict = {}
    for record in records:
        account, currency, amount = _amount_of(record)
        slot = totals.setdefault(account, {"currency": currency, "count": 0, "total": Decimal(0)})
        if slot["currency"] != currency:
            raise CloseError("close_mixed_currency",
                             "account %s holds both %s and %s; convert before closing"
                             % (account, slot["currency"], currency))
        slot["count"] += 1
        slot["total"] += Decimal(amount)
    return {account: {"currency": slot["currency"], "count": slot["count"],
                      "total": str(gama_money.quantize(slot["total"], slot["currency"]))}
            for account, slot in sorted(totals.items())}


def period_range(records: list, period: str) -> tuple[int, int]:
    """The contiguous 1-based range of records whose timestamp falls in `YYYY-MM` (UTC).

    A period is a human way to name a range; it is not permission to sum a scattered set. If the
    matching records are not consecutive, the period is refused rather than closed around a hole.
    """
    import datetime
    try:
        year, month = (int(part) for part in str(period).split("-", 1))
        if not 1 <= month <= 12:
            raise ValueError
    except (ValueError, TypeError):
        raise CloseError("close_bad_period", "period must look like 2026-12") from None
    if month == 12:
        stop = datetime.datetime(year + 1, 1, 1, tzinfo=datetime.timezone.utc)
    else:
        stop = datetime.datetime(year, month + 1, 1, tzinfo=datetime.timezone.utc)
    begin = datetime.datetime(year, month, 1, tzinfo=datetime.timezone.utc)
    picked = []
    for index, record in enumerate(records, 1):
        ts = record.get("ts")
        if ts is None:
            raise CloseError("close_no_timestamp",
                             "record %d has no ts, so it cannot be placed in a period" % index)
        at = datetime.datetime.fromtimestamp(float(ts), datetime.timezone.utc)
        if begin <= at < stop:
            picked.append(index)
    if not picked:
        raise CloseError("close_empty_period", "no receipts fall in %s" % period)
    if picked != list(range(picked[0], picked[-1] + 1)):
        raise CloseError("close_period_not_contiguous",
                         "%s matches records %s..%s with a gap inside" %
                         (period, picked[0], picked[-1]))
    return picked[0], picked[-1]


def build(ledger_path: str, start: int | None = None, end: int | None = None,
          previous: dict | None = None, period: str | None = None) -> dict:
    """Recompute the chain and sum the receipts in [start, end] into a closing body."""
    records = R.load_records(ledger_path)
    if not records:
        raise CloseError("close_empty_period", "the ledger has no receipts")
    for index, record in enumerate(records, 1):
        if record.get("scheme") == "gama-l.journal/1":
            raise CloseError("close_wrong_ledger",
                             "record %d is a journal entry; close sums receipts — a journal is closed with "
                             "`receipt journal-lock` and read with `receipt journal-balance`" % index)
    for index, record in enumerate(records, 1):
        if R.record_hash(record) != record.get("sha256"):
            raise CloseError("close_hash_mismatch", "record %d does not hash to its own digest"
                             % index)
    for index in range(1, len(records)):
        if str(records[index].get("prev")) != str(records[index - 1].get("sha256")):
            raise CloseError("close_chain_broken", "record %d does not link to record %d"
                             % (index + 1, index))
    if period:
        if start is not None or end is not None:
            raise CloseError("close_bad_period", "--period and --from/--to are different ranges")
        start, end = period_range(records, period)
    low = int(start) if start is not None else 1
    high = int(end) if end is not None else len(records)
    if low < 1 or high > len(records) or low > high:
        raise CloseError("close_range_outside",
                         "range %d..%d is outside a ledger of %d receipts" % (low, high, len(records)))
    window = records[low - 1:high]
    first_prev = str(window[0].get("prev") or "GENESIS")
    head = str(window[-1].get("sha256"))
    prev_close = "GENESIS"
    if previous:
        if int(previous.get("to_index", -1)) != low - 1:
            raise CloseError("close_gap", "previous closing ends at record %s, this one starts at %d"
                             % (previous.get("to_index"), low))
        if str(previous.get("head")) != first_prev:
            raise CloseError("close_prev_mismatch",
                             "previous closing names head %s, this window starts after %s"
                             % (previous.get("head"), first_prev))
        prev_close = str(previous.get("close_id"))
    accounts = _accounts(window)
    body = {
        "scheme": SCHEME,
        "ledger": str(ledger_path).split("/")[-1],
        "from_index": low,
        "to_index": high,
        "count": len(window),
        "first_prev": first_prev,
        "head": head,
        "records_digest": _records_digest(window),
        "accounts": accounts,
        "accounts_digest": gama_canon.digest(accounts, SCHEME + ".accounts"),
        "prev_close": prev_close,
        "total": str(sum((Decimal(item["total"]) for item in accounts.values()), Decimal(0))),
        "period": period,
        "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    }
    body["close_id"] = gama_canon.digest(body, SCHEME)
    return body


def sign(body: dict, seed: bytes) -> dict:
    """Attach the same Ed25519 signature the receipts use, over the close id."""
    public = R.ed25519_public_key(seed)
    signature = R.ed25519_sign(seed, bytes.fromhex(body["close_id"]))
    return dict(body, sig_alg="ed25519",
                key_id=hashlib.sha256(public).hexdigest()[:16],
                public_key=base64.b64encode(public).decode(),
                sig=base64.b64encode(signature).decode())


def verify(closing: dict, ledger_path: str | None = None, public_key: bytes | None = None) -> dict:
    """Check the closing's own digest, its signature, and — with a ledger — every number in it."""
    problems = []
    body = {key: value for key, value in closing.items()
            if key not in ("close_id", "sig", "sig_alg", "public_key", "key_id")}
    expected = gama_canon.digest(body, SCHEME)
    if expected != closing.get("close_id"):
        problems.append("close_id_mismatch")
    if closing.get("sig_alg") == "ed25519":
        try:
            ok = R.ed25519_verify(base64.b64decode(closing.get("public_key") or ""),
                                  base64.b64decode(closing.get("sig") or ""),
                                  bytes.fromhex(str(closing.get("close_id"))))
        except Exception:
            ok = False
        if not ok:
            problems.append("bad_signature")
        if public_key is not None:
            try:
                if base64.b64decode(closing.get("public_key") or "") != public_key:
                    problems.append("wrong_signer")
            except Exception:
                problems.append("wrong_signer")
    recomputed = None
    if ledger_path:
        try:
            recomputed = build(ledger_path, closing.get("from_index"), closing.get("to_index"))
        except CloseError as exc:
            problems.append(exc.code)
        if recomputed:
            for field in ("head", "count", "records_digest", "accounts_digest", "total",
                          "first_prev"):
                if str(recomputed.get(field)) != str(closing.get(field)):
                    problems.append("%s_mismatch" % field)
    return {"ok": not problems, "problems": problems, "from_index": closing.get("from_index"),
            "to_index": closing.get("to_index"), "count": closing.get("count"),
            "head": closing.get("head"), "accounts": len(closing.get("accounts") or {}),
            "total": closing.get("total"), "recomputed": recomputed is not None}


def to_csv(body: dict) -> str:
    """The closing as an accountant's table: one row per account, sorted, with the currency named.

    No grand-total row when the accounts hold more than one currency — adding BAM to EUR and calling
    it a total is the arithmetic this module refuses everywhere else.
    """
    accounts = body.get("accounts") or {}
    currencies = {item["currency"] for item in accounts.values()}
    lines = ["account,currency,count,total"]
    for account, item in sorted(accounts.items()):
        name = str(account)
        if any(ch in name for ch in ',"\n'):
            name = '"' + name.replace('"', '""') + '"'
        lines.append("%s,%s,%d,%s" % (name, item["currency"], item["count"], item["total"]))
    if len(currencies) == 1 and accounts:
        lines.append("TOTAL,%s,%d,%s" % (currencies.pop(),
                                         sum(item["count"] for item in accounts.values()),
                                         body.get("total")))
    return "\n".join(lines) + "\n"


def cover(closings: list) -> dict:
    """Which records a set of closings covers, which are missing, and whether they chain.

    Closings answer "what did the month add up to"; this answers the question that comes right after:
    "and is any stretch of the ledger unclosed?" Gaps are as important as totals, because an auditor
    shown three tidy months has no way to notice that April was never closed.
    """
    problems = []
    ordered = sorted(closings, key=lambda item: int(item.get("from_index", 0)))
    rows = []
    for item in ordered:
        try:
            low, high = int(item["from_index"]), int(item["to_index"])
        except (KeyError, TypeError, ValueError):
            problems.append("closing_without_range")
            continue
        if low < 1 or high < low:
            problems.append("bad_range: %s..%s" % (low, high))
            continue
        rows.append((low, high, item.get("close_id"), item.get("prev_close"), high - low + 1))
    gaps, overlaps = [], []
    previous = None
    for low, high, close_id, prev_close, _count in rows:
        if previous is not None:
            prev_high, prev_id = previous
            if low == prev_high + 1:
                if prev_close not in (None, prev_id):
                    problems.append("broken_close_chain: %s..%s names %s, previous is %s"
                                    % (low, high, str(prev_close)[:8], str(prev_id)[:8]))
            elif low > prev_high + 1:
                gaps.append({"after": prev_high, "before": low, "missing": low - prev_high - 1})
            else:
                overlaps.append({"from": low, "to": min(high, prev_high)})
        previous = (high, close_id)
    return {"ok": not problems and not gaps and not overlaps,
            "closings": len(rows),
            "covered_records": sum(row[4] for row in rows),
            "gaps": gaps, "overlaps": overlaps, "problems": problems,
            "ranges": [{"from_index": low, "to_index": high, "close_id": close_id}
                       for low, high, close_id, _prev, _count in rows]}